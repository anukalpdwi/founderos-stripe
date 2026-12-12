"""
Trace Logger — Structured Observability for the Email Outreach Agent Pipeline.

Logs every micro-agent step (input, output, model, latency, tokens) into SQLite
so you can pinpoint exactly which step introduced a hallucination.
"""

import uuid
import time
import json
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime
from contextlib import contextmanager

logger = logging.getLogger("trace_logger")


class TraceStep:
    """A single step in an agent trace."""
    def __init__(self, agent_name: str, step_name: str, model: str = "unknown"):
        self.id = str(uuid.uuid4())
        self.agent_name = agent_name
        self.step_name = step_name
        self.model = model
        self.input_summary: str = ""
        self.output_summary: str = ""
        self.tokens_used: int = 0
        self.latency_ms: float = 0
        self.error: Optional[str] = None
        self.started_at = time.time()

    def complete(self, output_summary: str = "", tokens: int = 0, error: str = None):
        self.latency_ms = round((time.time() - self.started_at) * 1000, 2)
        self.output_summary = output_summary[:500]  # Truncate for storage
        self.tokens_used = tokens
        self.error = error

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent_name": self.agent_name,
            "step_name": self.step_name,
            "model": self.model,
            "input_summary": self.input_summary,
            "output_summary": self.output_summary,
            "tokens_used": self.tokens_used,
            "latency_ms": self.latency_ms,
            "error": self.error,
        }


class AgentTrace:
    """
    A complete trace for one outreach pipeline run.
    Contains ordered steps from Research → Writer → Critic → (Reflexion iterations).
    """
    def __init__(self, user_id: str, prospect_name: str = ""):
        self.trace_id = str(uuid.uuid4())
        self.user_id = user_id
        self.prospect_name = prospect_name
        self.steps: List[TraceStep] = []
        self.started_at = datetime.utcnow().isoformat()
        self.completed_at: Optional[str] = None
        self.final_verdict: Optional[str] = None
        self.reflexion_count: int = 0

    @contextmanager
    def step(self, agent_name: str, step_name: str, model: str = "unknown"):
        """Context manager for timing a step."""
        trace_step = TraceStep(agent_name, step_name, model)
        try:
            yield trace_step
        except Exception as e:
            trace_step.complete(error=str(e))
            self.steps.append(trace_step)
            raise
        else:
            self.steps.append(trace_step)

    def complete(self, verdict: str = "unknown"):
        self.completed_at = datetime.utcnow().isoformat()
        self.final_verdict = verdict

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "user_id": self.user_id,
            "prospect_name": self.prospect_name,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "final_verdict": self.final_verdict,
            "reflexion_count": self.reflexion_count,
            "steps": [s.to_dict() for s in self.steps],
        }


# ============================================================================
# PERSISTENCE — Save / Retrieve traces from SQLite
# ============================================================================

def _ensure_trace_table():
    """Create traces table if it doesn't exist."""
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_traces (
                trace_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                prospect_name TEXT,
                started_at TEXT,
                completed_at TEXT,
                final_verdict TEXT,
                reflexion_count INTEGER DEFAULT 0,
                steps_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"Could not create trace table: {e}")


def save_trace(trace: AgentTrace):
    """Persist a completed trace to the database."""
    _ensure_trace_table()
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        conn.execute(
            """INSERT OR REPLACE INTO outreach_traces 
               (trace_id, user_id, prospect_name, started_at, completed_at, 
                final_verdict, reflexion_count, steps_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trace.trace_id, trace.user_id, trace.prospect_name,
                trace.started_at, trace.completed_at, trace.final_verdict,
                trace.reflexion_count, json.dumps([s.to_dict() for s in trace.steps])
            )
        )
        conn.commit()
        conn.close()
        logger.info(f"Saved trace {trace.trace_id} ({len(trace.steps)} steps)")
    except Exception as e:
        logger.error(f"Failed to save trace: {e}")


def get_trace(trace_id: str) -> Optional[dict]:
    """Retrieve a trace by ID."""
    _ensure_trace_table()
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        row = conn.execute(
            "SELECT * FROM outreach_traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
        conn.close()
        if row:
            data = dict(row)
            data["steps"] = json.loads(data.get("steps_json", "[]"))
            del data["steps_json"]
            return data
        return None
    except Exception as e:
        logger.error(f"Failed to get trace: {e}")
        return None


def get_user_traces(user_id: str, limit: int = 20) -> List[dict]:
    """Get recent traces for a user."""
    _ensure_trace_table()
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        rows = conn.execute(
            """SELECT trace_id, user_id, prospect_name, started_at, completed_at, 
                      final_verdict, reflexion_count 
               FROM outreach_traces WHERE user_id = ? 
               ORDER BY created_at DESC LIMIT ?""",
            (user_id, limit)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.error(f"Failed to get user traces: {e}")
        return []
