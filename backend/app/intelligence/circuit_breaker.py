"""
Central Provider Circuit Breaker & Health Monitor.

Tracks provider uptime, manages cooldowns, and enables instantaneous (0-second)
failover when an upstream model endpoint experiences 503 unavailability, 429 rate
limits, or authentication failures.
"""

import time
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from enum import Enum

logger = logging.getLogger("intelligence.circuit_breaker")


class ProviderState(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    TRIPPED = "tripped"


class ErrorCategory(str, Enum):
    SERVICE_UNAVAILABLE = "503_service_unavailable"
    RATE_LIMITED = "429_rate_limited"
    AUTH_FAILURE = "401_auth_failure"
    TIMEOUT = "timeout"
    SCHEMA_ERROR = "400_schema_error"
    UNKNOWN = "unknown"


class ProviderCircuitBreaker:
    """
    In-memory circuit breaker across all AI providers.
    Prevents repeated slow requests to failing or rate-limited providers.
    """

    _instance: Optional["ProviderCircuitBreaker"] = None

    def __init__(self):
        self._providers: Dict[str, Dict[str, Any]] = {
            "google": {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
            "omniroute": {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
            "groq": {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
            "anthropic": {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
            "huggingface": {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
        }

    @classmethod
    def get_instance(cls) -> "ProviderCircuitBreaker":
        if cls._instance is None:
            cls._instance = ProviderCircuitBreaker()
        return cls._instance

    @staticmethod
    def extract_provider(model_identifier: str) -> str:
        """Extract provider name from model string format."""
        m = model_identifier.lower()
        if m.startswith("google-gla:") or "gemini" in m and "google" in m:
            return "google"
        elif m.startswith("groq:") or "groq" in m:
            return "groq"
        elif m.startswith("anthropic:") or "claude" in m and "anthropic" in m:
            return "anthropic"
        elif m.startswith("huggingface:") or "hf:" in m:
            return "huggingface"
        elif m.startswith("openai:") or "omniroute" in m:
            return "omniroute"
        elif "gemini" in m:
            return "google"
        return "omniroute"

    def is_available(self, provider: str) -> bool:
        """Check if a provider is ready for requests."""
        info = self._providers.get(provider)
        if not info:
            return True

        if info["state"] == ProviderState.TRIPPED:
            now = time.time()
            if now > info["cooldown_until"]:
                info["state"] = ProviderState.DEGRADED
                logger.info(f"🔄 CircuitBreaker: Provider '{provider}' cooldown expired -> entering HALF-OPEN (degraded)")
                return True
            remaining = int(info["cooldown_until"] - now)
            logger.debug(f"🛑 CircuitBreaker: Provider '{provider}' is TRIPPED ({remaining}s remaining)")
            return False
        return True

    def record_success(self, provider: str):
        """Record successful invocation, restoring provider to HEALTHY."""
        info = self._providers.get(provider)
        if not info:
            return
        info["total_requests"] += 1
        info["consecutive_failures"] = 0
        info["cooldown_until"] = 0.0
        info["state"] = ProviderState.HEALTHY
        logger.debug(f"✅ CircuitBreaker: Provider '{provider}' confirmed HEALTHY")

    def record_failure(
        self,
        provider: str,
        error: Any,
        status_code: Optional[int] = None,
        retry_after: Optional[float] = None,
    ) -> ErrorCategory:
        """
        Record provider failure, classify category, and trip circuit if necessary.
        """
        info = self._providers.setdefault(
            provider,
            {
                "state": ProviderState.HEALTHY,
                "consecutive_failures": 0,
                "cooldown_until": 0.0,
                "last_error_category": None,
                "last_error_message": "",
                "last_failure_time": 0.0,
                "total_requests": 0,
                "total_failures": 0,
            },
        )

        info["total_requests"] += 1
        info["total_failures"] += 1
        info["consecutive_failures"] += 1
        info["last_failure_time"] = time.time()
        err_str = str(error)
        info["last_error_message"] = err_str[:250]

        category = self.classify_error(err_str, status_code)
        info["last_error_category"] = category.value

        now = time.time()

        if category == ErrorCategory.AUTH_FAILURE:
            # Fatal authentication error - trip for 1 hour to prevent burn
            cooldown_secs = 3600.0
            info["cooldown_until"] = now + cooldown_secs
            info["state"] = ProviderState.TRIPPED
            logger.error(
                f"🚨 CircuitBreaker: Provider '{provider}' AUTH FAILURE. Tripped for {int(cooldown_secs)}s: {err_str[:120]}"
            )

        elif category == ErrorCategory.RATE_LIMITED:
            # 429 rate limit
            cooldown_secs = retry_after if retry_after and retry_after > 0 else 60.0
            info["cooldown_until"] = now + cooldown_secs
            info["state"] = ProviderState.TRIPPED
            logger.warning(
                f"🚨 CircuitBreaker: Provider '{provider}' RATE LIMITED (429). Tripped for {int(cooldown_secs)}s"
            )

        elif category == ErrorCategory.SERVICE_UNAVAILABLE:
            # 503 High demand / unavailable
            # Trip on first 503 or consecutive 503s for 120s
            cooldown_secs = 120.0
            info["cooldown_until"] = now + cooldown_secs
            info["state"] = ProviderState.TRIPPED
            logger.warning(
                f"🚨 CircuitBreaker: Provider '{provider}' SERVICE UNAVAILABLE (503). Tripped for {int(cooldown_secs)}s: {err_str[:120]}"
            )

        elif category == ErrorCategory.TIMEOUT:
            if provider == "omniroute":
                # Local proxy dead - trip immediately for 180s
                cooldown_secs = 180.0
                info["cooldown_until"] = now + cooldown_secs
                info["state"] = ProviderState.TRIPPED
                logger.warning(f"🚨 CircuitBreaker: Provider '{provider}' timed out. Tripped for {int(cooldown_secs)}s to protect pipeline latency")
            elif info["consecutive_failures"] >= 2:
                cooldown_secs = 60.0
                info["cooldown_until"] = now + cooldown_secs
                info["state"] = ProviderState.TRIPPED
                logger.warning(f"🚨 CircuitBreaker: Provider '{provider}' consecutive timeouts ({info['consecutive_failures']}). Tripped for {int(cooldown_secs)}s")
            else:
                info["state"] = ProviderState.DEGRADED

        elif category == ErrorCategory.SCHEMA_ERROR:
            # Client-side / output validation error - do NOT trip provider circuit breaker
            # Provider is alive, but prompt or model output format failed
            logger.info(
                f"ℹ️ CircuitBreaker: Provider '{provider}' encountered schema validation error. Keeping provider open."
            )

        else:
            if info["consecutive_failures"] >= 3:
                info["cooldown_until"] = now + 60.0
                info["state"] = ProviderState.TRIPPED
                logger.warning(f"🚨 CircuitBreaker: Provider '{provider}' repeated failures. Tripped for 60s")
            else:
                info["state"] = ProviderState.DEGRADED

        return category

    @staticmethod
    def classify_error(error_str: str, status_code: Optional[int] = None) -> ErrorCategory:
        """Classify error into deterministic categories."""
        err_lower = error_str.lower()

        if status_code == 401 or status_code == 403 or any(k in err_lower for k in ["401", "403", "unauthorized", "invalid api key", "forbidden"]):
            return ErrorCategory.AUTH_FAILURE

        if status_code == 429 or any(k in err_lower for k in ["429", "rate limit", "quota exceeded", "resource_exhausted"]):
            return ErrorCategory.RATE_LIMITED

        if status_code == 503 or status_code == 502 or status_code == 504 or any(
            k in err_lower for k in ["503", "502", "504", "high demand", "unavailable", "overloaded", "capacity", "spikes in demand"]
        ):
            return ErrorCategory.SERVICE_UNAVAILABLE

        if "timeout" in err_lower or "timed out" in err_lower or status_code == 408:
            return ErrorCategory.TIMEOUT

        if any(k in err_lower for k in ["tool_use_failed", "tool choice is required", "output validation", "unexpectedmodelbehavior", "validation error"]):
            return ErrorCategory.SCHEMA_ERROR

        return ErrorCategory.UNKNOWN

    def filter_candidate_models(self, candidate_models: List[str]) -> List[str]:
        """
        Reorder and filter candidates based on circuit breaker status.
        Healthy models are prioritized; tripped models are moved to the end or excluded.
        """
        healthy: List[str] = []
        tripped: List[str] = []

        for model in candidate_models:
            provider = self.extract_provider(model)
            if self.is_available(provider):
                healthy.append(model)
            else:
                tripped.append(model)

        if healthy:
            return healthy + tripped
        # If all tripped, return the original order
        return candidate_models

    def get_status(self) -> Dict[str, Any]:
        """Return diagnostic status of all providers."""
        now = time.time()
        return {
            provider: {
                "state": data["state"].value if isinstance(data["state"], ProviderState) else data["state"],
                "is_available": self.is_available(provider),
                "cooldown_remaining_sec": max(0, int(data["cooldown_until"] - now)),
                "consecutive_failures": data["consecutive_failures"],
                "last_error_category": data["last_error_category"],
                "total_requests": data["total_requests"],
                "total_failures": data["total_failures"],
            }
            for provider, data in self._providers.items()
        }

    def reset(self):
        """Alias for reset_all."""
        self.reset_all()

    def reset_all(self):
        """Reset all circuit breakers (primarily for tests)."""
        for provider, data in self._providers.items():
            data["state"] = ProviderState.HEALTHY
            data["consecutive_failures"] = 0
            data["cooldown_until"] = 0.0
            data["last_error_category"] = None
            data["last_error_message"] = ""
            data["last_failure_time"] = 0.0
            data["total_requests"] = 0
            data["total_failures"] = 0


# Global singleton
circuit_breaker = ProviderCircuitBreaker.get_instance()
