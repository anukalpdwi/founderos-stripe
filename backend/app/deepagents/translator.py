"""
EventTranslator — Maps DeepAgent lifecycle events to the existing
FounderOS WebSocket / streaming event schema so the frontend never breaks.

The legacy frontend expects events shaped like:
  {"type": "progress",    "message": "..."}
  {"type": "step_update", "step": "..."}
  {"type": "final_output","data": {...}}

DeepAgents emits events such as:
  agent_started, agent_step, tool_call, subagent_started, agent_completed

This module bridges the two worlds.
"""

import json
import time
import logging
from typing import Any, Dict, Optional, Callable, Awaitable

logger = logging.getLogger("deepagents.translator")


# ---------------------------------------------------------------------------
# Core mapping table
# ---------------------------------------------------------------------------
_EVENT_MAP = {
    "agent_started":    ("progress",    lambda e: e.get("agent_name", "Agent") + " started"),
    "agent_thinking":   ("step_update", lambda e: "thinking"),
    "tool_call":        ("step_update", lambda e: e.get("tool_name", "processing")),
    "subagent_started": ("progress",    lambda e: "Delegating to " + e.get("agent_name", "sub-agent")),
    "agent_completed":  ("final_output", None),  # handled specially
}


def translate_event(deep_event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a single DeepAgent event dict into the legacy frontend format.

    Parameters
    ----------
    deep_event : dict
        Must contain at least ``{"event": "<event_type>", ...}``.

    Returns
    -------
    dict
        A frontend-compatible event packet.
    """
    event_type = deep_event.get("event", "unknown")
    mapping = _EVENT_MAP.get(event_type)

    if mapping is None:
        # Unknown event — pass through as a generic progress message
        return {
            "type": "progress",
            "message": f"[{event_type}] {json.dumps(deep_event.get('data', {}))[:120]}"
        }

    frontend_type, build_value = mapping

    if frontend_type == "final_output":
        return {
            "type": "final_output",
            "data": deep_event.get("result", deep_event.get("data", {}))
        }

    if frontend_type == "step_update":
        return {
            "type": "step_update",
            "step": build_value(deep_event) if callable(build_value) else str(build_value)
        }

    # progress
    return {
        "type": "progress",
        "message": build_value(deep_event) if callable(build_value) else str(build_value)
    }


# ---------------------------------------------------------------------------
# Observability wrapper
# ---------------------------------------------------------------------------

class AgentObserver:
    """
    Lightweight observability layer that wraps a DeepAgent run and collects
    metrics: runtime, token usage, tool calls, errors, and loop counts.

    Usage
    -----
    observer = AgentObserver(agent_name="marketing")
    observer.on_event(deep_event)       # call for every lifecycle event
    observer.finish(result_or_error)    # call when done
    metrics = observer.metrics()        # retrieve summary dict
    """

    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self._start = time.time()
        self._tool_calls: list[Dict] = []
        self._errors: list[str] = []
        self._loops = 0
        self._tokens_in = 0
        self._tokens_out = 0
        self._finished = False

    def on_event(self, event: Dict[str, Any]) -> None:
        etype = event.get("event", "")
        if etype == "tool_call":
            self._tool_calls.append({
                "tool": event.get("tool_name", "unknown"),
                "ts": time.time(),
            })
        elif etype == "agent_step":
            self._loops += 1
        elif etype == "error":
            self._errors.append(str(event.get("message", ""))[:200])

        # Token usage (if the runtime reports it)
        usage = event.get("usage", {})
        self._tokens_in += usage.get("input_tokens", 0)
        self._tokens_out += usage.get("output_tokens", 0)

    def finish(self, result: Any = None, error: str = None) -> None:
        self._finished = True
        if error:
            self._errors.append(error[:200])

    def metrics(self) -> Dict[str, Any]:
        elapsed = time.time() - self._start
        return {
            "agent": self.agent_name,
            "runtime_seconds": round(elapsed, 3),
            "tool_calls": len(self._tool_calls),
            "tool_details": self._tool_calls,
            "loops": self._loops,
            "tokens_in": self._tokens_in,
            "tokens_out": self._tokens_out,
            "errors": self._errors,
            "finished": self._finished,
        }

    def log_summary(self) -> None:
        m = self.metrics()
        logger.info(
            f"📊 [{m['agent']}] "
            f"runtime={m['runtime_seconds']}s  "
            f"tools={m['tool_calls']}  "
            f"loops={m['loops']}  "
            f"tokens_in={m['tokens_in']}  "
            f"tokens_out={m['tokens_out']}  "
            f"errors={len(m['errors'])}"
        )
