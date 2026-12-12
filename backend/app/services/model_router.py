"""
Smart Model Router — Cost-Optimized Multi-Model Intelligence (Phase 4)

Problem: Using Claude/Gemini for EVERYTHING is expensive.
Solution: Route tasks to the cheapest model that can handle them.

Model Tier Strategy ($0 Budget Optimization):
  ┌─────────────────────────────────────────────────────┐
  │  TIER 1: HEAVY THINKING ($$$)                       │
  │  Claude 3.5 Sonnet / Gemini 2.0 Flash               │
  │  → Email drafting, research synthesis, critic review │
  │  → Complex reasoning that impacts conversion rates   │
  ├─────────────────────────────────────────────────────┤
  │  TIER 2: MEDIUM TASKS ($$)                          │
  │  Groq (Llama 3.3 70B) / Gemini Flash                │
  │  → Reply classification, content generation          │
  │  → Structured output that doesn't need creativity    │
  ├─────────────────────────────────────────────────────┤
  │  TIER 3: CHEAP TASKS ($)                            │
  │  Local patterns / embeddings / cached results        │
  │  → Intent classification (regex patterns!)           │
  │  → Sentiment check, entity extraction                │
  │  → Deduplication, data formatting                    │
  └─────────────────────────────────────────────────────┘

Result: 60-70% of tasks can run on Tier 2/3, cutting costs dramatically.
"""

import os
import json
import time
import logging
from typing import Dict, Any, Optional
from datetime import datetime, timezone

logger = logging.getLogger("model_router")


# =============================================================================
# MODEL DEFINITIONS
# =============================================================================

class ModelTier:
    TIER_1_HEAVY = "tier_1_heavy"   # Creative, nuanced, high-stakes
    TIER_2_MEDIUM = "tier_2_medium" # Structured, classification, moderate
    TIER_3_CHEAP = "tier_3_cheap"   # Pattern matching, simple extraction


# Model configurations with estimated cost per 1K tokens
MODEL_CATALOG = {
    # Tier 1: Heavy Thinking
    "claude-3-5-sonnet": {
        "tier": ModelTier.TIER_1_HEAVY,
        "provider": "anthropic",
        "model_id": "claude-3-5-sonnet-latest",
        "pydantic_deep_id": "anthropic:claude-3-5-sonnet-latest",
        "cost_per_1k_input": 0.003,
        "cost_per_1k_output": 0.015,
        "max_tokens": 8192,
        "strengths": ["creative_writing", "complex_reasoning", "nuance"]
    },
    "gemini-2-flash": {
        "tier": ModelTier.TIER_1_HEAVY,
        "provider": "google",
        "model_id": "gemini-2.0-flash",
        "pydantic_deep_id": "google-gla:gemini-2.0-flash",
        "cost_per_1k_input": 0.0001,
        "cost_per_1k_output": 0.0004,
        "max_tokens": 8192,
        "strengths": ["fast", "structured_output", "large_context"]
    },

    # Tier 2: Medium Tasks
    "groq-compound": {
        "tier": ModelTier.TIER_2_MEDIUM,
        "provider": "groq",
        "model_id": "openai/gpt-oss-120b",
        "pydantic_deep_id": "groq:openai/gpt-oss-120b",
        "cost_per_1k_input": 0.0001,
        "cost_per_1k_output": 0.0002,
        "max_tokens": 4096,
        "strengths": ["classification", "structured_output", "fast", "tool_calling"]
    },

    # Tier 3: Cheap Fallback
    "groq-compound-mini": {
        "tier": ModelTier.TIER_3_CHEAP,
        "provider": "groq",
        "model_id": "openai/gpt-oss-20b",
        "pydantic_deep_id": "groq:openai/gpt-oss-20b",
        "cost_per_1k_input": 0.0001,
        "cost_per_1k_output": 0.0002,
        "max_tokens": 4096,
        "strengths": ["fast", "lightweight", "cheap"]
    },
    "omniroute-default": {
        "tier": ModelTier.TIER_1_HEAVY,
        "provider": "omniroute",
        "model_id": "omniroute-default",
        "pydantic_deep_id": "openai:omniroute-default",
        "cost_per_1k_input": 0.0000,
        "cost_per_1k_output": 0.0000,
        "max_tokens": 8192,
        "strengths": ["gateway", "resilient_routing"]
    }
}


# Global status to manage 429 rate limits across the app
_PROVIDER_STATUS = {
    "google": {"available": True, "cooldown_until": 0},
    "groq": {"available": True, "cooldown_until": 0},
    "anthropic": {"available": True, "cooldown_until": 0},
    "huggingface": {"available": True, "cooldown_until": 0},
    "omniroute": {"available": True, "cooldown_until": 0}
}


def _update_cooldown(provider: str, minutes: int = 5):
    """Mark a provider as cooling down after an error."""
    try:
        from app.intelligence.circuit_breaker import circuit_breaker
        circuit_breaker.record_failure(provider, "Service cooldown requested", status_code=503)
    except Exception:
        pass
    _PROVIDER_STATUS[provider]["available"] = False
    _PROVIDER_STATUS[provider]["cooldown_until"] = time.time() + (minutes * 60)
    logger.warning(f"🚨 Provider '{provider}' entered cooldown for {minutes}m due to rate limits.")


def _check_availability(provider: str) -> bool:
    """Check if a provider is currently out of cooldown."""
    try:
        from app.intelligence.circuit_breaker import circuit_breaker
        if not circuit_breaker.is_available(provider):
            return False
    except Exception:
        pass
    status = _PROVIDER_STATUS.get(provider, {"available": True, "cooldown_until": 0})
    if not status["available"]:
        if time.time() > status["cooldown_until"]:
            status["available"] = True
            logger.info(f"✅ Provider '{provider}' graduated from cooldown.")
            return True
        return False
    return True


# =============================================================================
# TASK-TO-TIER MAPPING
# =============================================================================

TASK_ROUTING = {
    # Tier 1: These tasks NEED the best model
    "email_drafting": ModelTier.TIER_1_HEAVY,
    "email_revision": ModelTier.TIER_1_HEAVY,
    "research_synthesis": ModelTier.TIER_1_HEAVY,
    "meeting_proposal": ModelTier.TIER_1_HEAVY,
    "style_analysis": ModelTier.TIER_1_HEAVY,

    # Tier 2: These tasks need a good model but not the best
    "reply_classification": ModelTier.TIER_2_MEDIUM,
    "critic_evaluation": ModelTier.TIER_2_MEDIUM,
    "content_generation": ModelTier.TIER_2_MEDIUM,
    "data_extraction": ModelTier.TIER_2_MEDIUM,
    "entity_extraction": ModelTier.TIER_2_MEDIUM,
    "firewall_check": ModelTier.TIER_2_MEDIUM,

    # Tier 3: These can be done locally (no LLM needed)
    "intent_classification": ModelTier.TIER_3_CHEAP,  # Already done with regex!
    "sentiment_analysis": ModelTier.TIER_3_CHEAP,
    "deduplication": ModelTier.TIER_3_CHEAP,
    "data_formatting": ModelTier.TIER_3_CHEAP,
}


# =============================================================================
# COST TRACKER — Track actual spending per model
# =============================================================================

class CostTracker:
    """Track API costs by model and task type."""

    _instance = None

    def __init__(self):
        self._calls: list = []
        self._session_start = datetime.now(timezone.utc).isoformat()

    @classmethod
    def get(cls) -> "CostTracker":
        if cls._instance is None:
            cls._instance = CostTracker()
        return cls._instance

    def log_call(
        self,
        model: str,
        task: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: float = 0,
        cached: bool = False
    ):
        """Log a model API call with token usage."""
        model_info = MODEL_CATALOG.get(model, {})
        cost_in = (tokens_in / 1000) * model_info.get("cost_per_1k_input", 0.001)
        cost_out = (tokens_out / 1000) * model_info.get("cost_per_1k_output", 0.002)
        total_cost = 0 if cached else (cost_in + cost_out)

        entry = {
            "model": model,
            "task": task,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": round(total_cost, 6),
            "latency_ms": round(latency_ms, 1),
            "cached": cached,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        self._calls.append(entry)
        logger.debug(f"💰 [{model}] {task}: ${total_cost:.6f} ({tokens_in}+{tokens_out} tokens)")

    def get_session_summary(self) -> Dict[str, Any]:
        """Get a summary of costs for the current session."""
        total_cost = sum(c["cost_usd"] for c in self._calls)
        total_tokens = sum(c["tokens_in"] + c["tokens_out"] for c in self._calls)
        cached_calls = sum(1 for c in self._calls if c.get("cached"))

        by_model = {}
        for c in self._calls:
            model = c["model"]
            if model not in by_model:
                by_model[model] = {"calls": 0, "cost": 0, "tokens": 0}
            by_model[model]["calls"] += 1
            by_model[model]["cost"] += c["cost_usd"]
            by_model[model]["tokens"] += c["tokens_in"] + c["tokens_out"]

        by_task = {}
        for c in self._calls:
            task = c["task"]
            if task not in by_task:
                by_task[task] = {"calls": 0, "cost": 0}
            by_task[task]["calls"] += 1
            by_task[task]["cost"] += c["cost_usd"]

        return {
            "session_start": self._session_start,
            "total_calls": len(self._calls),
            "total_cost_usd": round(total_cost, 4),
            "total_tokens": total_tokens,
            "cached_calls": cached_calls,
            "estimated_savings": round(cached_calls * 0.002, 4),
            "by_model": {k: {**v, "cost": round(v["cost"], 4)} for k, v in by_model.items()},
            "by_task": {k: {**v, "cost": round(v["cost"], 4)} for k, v in by_task.items()},
        }

    def persist_to_db(self, user_id: str):
        """Save session cost data to SQLite for dashboard display."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()

            conn.execute("""
                CREATE TABLE IF NOT EXISTS cost_tracking (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_data TEXT NOT NULL,
                    total_cost REAL,
                    total_calls INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            summary = self.get_session_summary()
            conn.execute(
                "INSERT INTO cost_tracking (user_id, session_data, total_cost, total_calls) VALUES (?, ?, ?, ?)",
                (user_id, json.dumps(summary), summary["total_cost_usd"], summary["total_calls"])
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning(f"Failed to persist cost data: {e}")


# =============================================================================
# SMART ROUTER
# =============================================================================

def get_best_model(task: str, prefer_fast: bool = False) -> Dict[str, Any]:
    """
    Get the optimal model for a given task, considering:
    1. Task complexity tier
    2. Available API keys
    3. Cost optimization

    Returns a dict with model info for use by agents.
    """
    tier = TASK_ROUTING.get(task, ModelTier.TIER_1_HEAVY)

    # Get available models for this tier
    candidates = []
    for name, info in MODEL_CATALOG.items():
        if info["tier"] == tier:
            provider = info["provider"]
            # Check availability (cooldown) and API keys
            if not _check_availability(provider):
                continue
                
            if provider == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
                candidates.append((name, info))
            elif provider == "google" and os.getenv("GOOGLE_API_KEY"):
                candidates.append((name, info))
            elif provider == "groq" and os.getenv("GROQ_API_KEY"):
                candidates.append((name, info))
            elif provider == "huggingface" and os.getenv("HUGGINGFACE_API_TOKEN"):
                candidates.append((name, info))
            elif provider == "omniroute" and os.getenv("OMNIROUTE_API_KEY"):
                candidates.append((name, info))

    # If no candidates at this tier, try the next tier up
    if not candidates:
        tier_sequence = [ModelTier.TIER_3_CHEAP, ModelTier.TIER_2_MEDIUM, ModelTier.TIER_1_HEAVY]
        current_idx = tier_sequence.index(tier) if tier in tier_sequence else 0
        for fallback_tier in tier_sequence[current_idx + 1:]:
            for name, info in MODEL_CATALOG.items():
                if info["tier"] == fallback_tier:
                    if info["provider"] == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
                        candidates.append((name, info))
                    elif info["provider"] == "google" and os.getenv("GOOGLE_API_KEY"):
                        candidates.append((name, info))
                    elif info["provider"] == "groq" and os.getenv("GROQ_API_KEY"):
                        candidates.append((name, info))
                    elif info["provider"] == "omniroute" and os.getenv("OMNIROUTE_API_KEY"):
                        candidates.append((name, info))
            if candidates:
                break

    if not candidates:
        # Final fallback
        return {
            "name": "gemini-2-flash",
            "model_id": "gemini-2.0-flash",
            "pydantic_deep_id": "google-gla:gemini-2.0-flash",
            "tier": ModelTier.TIER_1_HEAVY,
            "provider": "google"
        }

    # Sort by cost (cheapest first) unless we prefer fast
    if prefer_fast:
        candidates.sort(key=lambda x: x[1].get("latency_priority", 0))
    else:
        candidates.sort(key=lambda x: x[1]["cost_per_1k_input"])

    best_name, best_info = candidates[0]

    logger.info(f"🧠 Model Router: {task} → {best_name} (tier: {tier})")

    return {
        "name": best_name,
        "model_id": best_info["model_id"],
        "pydantic_deep_id": best_info["pydantic_deep_id"],
        "tier": tier,
        "provider": best_info["provider"],
        "info": best_info
    }


# =============================================================================
# RESILIENT EXECUTION ENGINE
# =============================================================================

async def call_ai_resilient(task: str, prompt: str, system_prompt: str = "You are a helpful AI co-founder.") -> str:
    """
    Execute an AI prompt with Triple-Brain failover logic.
    Gemini -> Groq -> HuggingFace.
    """
    import asyncio
    
    # 1. Get the list of providers in priority order for this task
    # We'll manually sequence them for maximum resilience
    providers_to_try = ["google", "groq", "huggingface"]
    if os.getenv("PRIORITIZE_GROQ", "false").lower() == "true":
        providers_to_try = ["groq", "google", "huggingface"]
        
    if os.getenv("OMNIROUTE_API_KEY"):
        providers_to_try.insert(0, "omniroute")
    
    last_error = "No models available"
    
    for provider in providers_to_try:
        # Check if provider is in cooldown
        if not _check_availability(provider):
            continue
            
        # Check API key
        if provider == "google" and not os.getenv("GOOGLE_API_KEY"): continue
        if provider == "groq" and not os.getenv("GROQ_API_KEY"): continue
        if provider == "huggingface" and not os.getenv("HUGGINGFACE_API_TOKEN"): continue
        if provider == "omniroute" and not os.getenv("OMNIROUTE_API_KEY"): continue
        
        # Determine specific model for this provider
        model_name = "omniroute-default" if provider == "omniroute" else \
                     "gemini-2-flash" if provider == "google" else \
                     "groq-compound" if provider == "groq" else "groq-compound-mini"
        model_info = MODEL_CATALOG[model_name]
        
        logger.info(f"🚀 Executing task '{task}' via {provider}...")
        
        start_time = time.time()
        try:
            if provider == "omniroute":
                import httpx
                base_url = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1").rstrip("/")
                async with httpx.AsyncClient() as client:
                    resp = await client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {os.getenv('OMNIROUTE_API_KEY')}"},
                        json={
                            "model": "auto/best-chat",
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": prompt}
                            ],
                            "temperature": 0.2,
                            "stream": False
                        },
                        timeout=30.0
                    )
                    if resp.status_code == 429:
                        _update_cooldown("omniroute")
                        raise Exception("OmniRoute 429")
                    elif resp.status_code != 200:
                        raise Exception(f"OmniRoute error: {resp.status_code} - {resp.text}")
                    
                    data = resp.json()
                    result = data["choices"][0]["message"]["content"]
                    latency = (time.time() - start_time) * 1000
                    CostTracker.get().log_call(model_name, task, latency_ms=latency)
                    return result.strip()

            elif provider == "google":
                import google.generativeai as genai
                genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
                model = genai.GenerativeModel(model_info["model_id"])
                # Add a retry for network glitches
                for attempt in range(2):
                    try:
                        resp = await model.generate_content_async(prompt)
                        if resp.text:
                            # Log success and cost
                            latency = (time.time() - start_time) * 1000
                            CostTracker.get().log_call(model_name, task, latency_ms=latency)
                            return resp.text.strip()
                    except Exception as e:
                        if "429" in str(e):
                            logger.warning(f"⚠️ Gemini 429 on attempt {attempt+1}. Retrying...")
                            await asyncio.sleep(2 * (attempt + 1))
                        else: raise e
                
            elif provider == "groq":
                import httpx
                async with httpx.AsyncClient() as client:
                    resp = await client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}"},
                        json={
                            "model": model_info["model_id"],
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": prompt}
                            ],
                            "temperature": 0.2
                        },
                        timeout=30.0
                    )
                    if resp.status_code == 429:
                        _update_cooldown("groq")
                        raise Exception("Groq 429")
                    
                    data = resp.json()
                    result = data["choices"][0]["message"]["content"]
                    latency = (time.time() - start_time) * 1000
                    CostTracker.get().log_call(model_name, task, latency_ms=latency)
                    return result.strip()
                    
            elif provider == "huggingface":
                from huggingface_hub import InferenceClient
                client = InferenceClient(token=os.getenv("HUGGINGFACE_API_TOKEN"))
                response = client.chat_completion(
                    model=model_info["model_id"],
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=1000,
                    temperature=0.2
                )
                result = response.choices[0].message.content
                latency = (time.time() - start_time) * 1000
                CostTracker.get().log_call(model_name, task, latency_ms=latency)
                return result.strip()
                
        except Exception as e:
            last_error = str(e)
            if "429" in str(e) or "limit" in str(e).lower():
                _update_cooldown(provider)
            logger.warning(f"⚠️ Provider '{provider}' failed for '{task}': {e}. Falling back...")
            
    logger.error(f"❌ ALL BRAINS EXHAUSTED for task '{task}'. Last error: {last_error}")
    return ""


def call_ai_resilient_sync(task: str, prompt: str, system_prompt: str = "You are a helpful AI co-founder.") -> str:
    """Synchronous wrapper for call_ai_resilient."""
    import asyncio
    try:
        # Check if loop is already running in current thread
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running():
                # We are in an event loop, use a ThreadPool to run the coroutine
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    return pool.submit(asyncio.run, call_ai_resilient(task, prompt, system_prompt)).result()
        except RuntimeError:
            # No event loop, we can safe-run asyncio.run
            return asyncio.run(call_ai_resilient(task, prompt, system_prompt))
    except Exception as e:
        logger.error(f"Sync wrapper failed: {e}")
        return ""


def format_cost_for_chat(user_id: str = None) -> str:
    """Format session cost summary for Jarvis chat display."""
    tracker = CostTracker.get()
    summary = tracker.get_session_summary()

    if summary["total_calls"] == 0:
        return "No API calls tracked yet this session."

    lines = [
        "## 💰 Token Usage Dashboard",
        f"*Session started: {summary['session_start']}*\n",
        f"**Total Calls**: {summary['total_calls']}",
        f"**Total Cost**: ${summary['total_cost_usd']:.4f}",
        f"**Total Tokens**: {summary['total_tokens']:,}",
        f"**Cache Hits**: {summary['cached_calls']} (saved ~${summary['estimated_savings']:.4f})",
        "",
        "### By Model",
    ]

    for model, data in summary["by_model"].items():
        lines.append(f"  • **{model}**: {data['calls']} calls, ${data['cost']:.4f}, {data['tokens']:,} tokens")

    lines.append("\n### By Task")
    for task, data in summary["by_task"].items():
        lines.append(f"  • **{task}**: {data['calls']} calls, ${data['cost']:.4f}")

    return "\n".join(lines)
