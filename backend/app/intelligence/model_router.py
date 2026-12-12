"""
Model Router Service — Standalone intelligence layer model selection.

Returns a structured ModelSelection instead of a raw dict.
Wraps the existing model_router.py provider cooldown and failover logic,
and integrates with user execution preferences.
"""

import os
import time
import logging
from typing import Optional
from pydantic import BaseModel

logger = logging.getLogger("intelligence.model_router")

# ============================================================================
# MODEL SELECTION RESPONSE
# ============================================================================

class ModelSelection(BaseModel):
    name: str
    provider: str
    model_id: str
    temperature: float = 0.2
    timeout: int = 30
    retries: int = 2
    reasoning_level: str = "medium"  # low | medium | high

# ============================================================================
# MODEL CATALOG (mirrors existing model_router.py but structured)
# ============================================================================

MODEL_CATALOG = {
    "omniroute-default": {
        "provider": "omniroute",
        "model_id": "omniroute-default",
        "tier": "heavy",
        "env_key": "OMNIROUTE_API_KEY",
        "priority": 0,
    },
    "gemini-2-flash": {
        "provider": "google",
        "model_id": "gemini-2.0-flash",
        "tier": "heavy",
        "env_key": "GOOGLE_API_KEY",
        "priority": 1,
    },
    "claude-3-5-sonnet": {
        "provider": "anthropic",
        "model_id": "claude-3-5-sonnet-latest",
        "tier": "heavy",
        "env_key": "ANTHROPIC_API_KEY",
        "priority": 2,
    },
    "groq-compound": {
        "provider": "groq",
        "model_id": "openai/gpt-oss-120b",
        "tier": "medium",
        "env_key": "GROQ_API_KEY",
        "priority": 3,
    },
    "groq-compound-mini": {
        "provider": "groq",
        "model_id": "openai/gpt-oss-20b",
        "tier": "cheap",
        "env_key": "GROQ_API_KEY",
        "priority": 4,
    },
}

# Provider cooldown state
_PROVIDER_STATUS = {
    "google": {"available": True, "cooldown_until": 0},
    "anthropic": {"available": True, "cooldown_until": 0},
    "groq": {"available": True, "cooldown_until": 0},
    "huggingface": {"available": True, "cooldown_until": 0},
    "omniroute": {"available": True, "cooldown_until": 0},
}

# ============================================================================
# MODEL ROUTER SERVICE
# ============================================================================

class ModelRouterService:
    """
    Standalone service for selecting the optimal model for a task.
    Integrates with user execution preferences for temperature, reasoning, and model overrides.
    """

    @staticmethod
    def mark_cooldown(provider: str, minutes: int = 5) -> None:
        """Mark a provider as cooling down after a rate-limit or failure."""
        try:
            from app.intelligence.circuit_breaker import circuit_breaker
            circuit_breaker.record_failure(provider, "Provider cooldown requested", status_code=503)
        except Exception:
            pass

        if provider in _PROVIDER_STATUS:
            _PROVIDER_STATUS[provider]["available"] = False
            _PROVIDER_STATUS[provider]["cooldown_until"] = time.time() + (minutes * 60)
            logger.warning(f"🚨 Provider '{provider}' entered cooldown for {minutes}m")

    @staticmethod
    def _is_available(provider: str) -> bool:
        """Check if a provider is past its cooldown period."""
        status = _PROVIDER_STATUS.get(provider, {"available": True, "cooldown_until": 0})
        try:
            from app.intelligence.circuit_breaker import circuit_breaker
            # If local status was manually reset (e.g. in tests), sync circuit breaker
            if status.get("available") and status.get("cooldown_until") == 0 and not circuit_breaker.is_available(provider):
                circuit_breaker.record_success(provider)
            if not circuit_breaker.is_available(provider):
                return False
        except Exception:
            pass

        if not status["available"]:
            if time.time() > status["cooldown_until"]:
                status["available"] = True
                logger.info(f"✅ Provider '{provider}' graduated from cooldown")
                return True
            return False
        return True

    @staticmethod
    def _has_api_key(entry: dict) -> bool:
        """Check if the required API key is configured."""
        env_key = entry.get("env_key", "")
        return bool(os.getenv(env_key))

    @staticmethod
    def select_model(
        task: str = "general",
        preferred_model: Optional[str] = None,
        temperature: float = 0.2,
        reasoning_level: str = "medium",
    ) -> ModelSelection:
        """
        Select the best available model for a task.

        Priority:
        1. User's preferred_model (if available and not cooling down)
        2. Fallback through MODEL_CATALOG by priority order
        3. Hardcoded gemini-2-flash as final fallback
        """

        # 1. Try user's preferred model first
        if preferred_model and preferred_model in MODEL_CATALOG:
            entry = MODEL_CATALOG[preferred_model]
            if ModelRouterService._is_available(entry["provider"]) and ModelRouterService._has_api_key(entry):
                logger.info(f"🧠 ModelRouter: {task} → {preferred_model} (user preference)")
                return ModelSelection(
                    name=preferred_model,
                    provider=entry["provider"],
                    model_id=entry["model_id"],
                    temperature=temperature,
                    reasoning_level=reasoning_level,
                )

        # 2. Iterate through catalog by priority
        sorted_models = sorted(MODEL_CATALOG.items(), key=lambda x: x[1]["priority"])
        for name, entry in sorted_models:
            if ModelRouterService._is_available(entry["provider"]) and ModelRouterService._has_api_key(entry):
                logger.info(f"🧠 ModelRouter: {task} → {name} (priority fallback)")
                return ModelSelection(
                    name=name,
                    provider=entry["provider"],
                    model_id=entry["model_id"],
                    temperature=temperature,
                    reasoning_level=reasoning_level,
                )

        # 3. Final hardcoded fallback
        logger.warning(f"🧠 ModelRouter: {task} → gemini-2-flash (final fallback, no providers available)")
        return ModelSelection(
            name="gemini-2-flash",
            provider="google",
            model_id="gemini-2.0-flash",
            temperature=temperature,
            reasoning_level=reasoning_level,
        )
