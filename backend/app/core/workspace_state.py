"""
FounderOS Workspace State Manager — The "NOW" layer.

Memory is FOREVER. State is NOW.

This manager tracks ephemeral workspace status: running missions,
pending approvals, active campaigns, today's priorities. It is what
the founder sees when they open FounderOS each morning.

State is stored in SQLite (workspace_state table) but treated as
mutable and short-lived. Memory records, by contrast, persist and
have lifecycle metadata.
"""
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.db.database import get_db_connection

logger = logging.getLogger("founderos.workspace_state")


# ---------------------------------------------------------------------------
# State categories
# ---------------------------------------------------------------------------

class StateCategory:
    MISSIONS = "missions"
    CAMPAIGNS = "campaigns"
    APPROVALS = "approvals"
    PRIORITIES = "priorities"
    MEETINGS = "meetings"
    GENERAL = "general"


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

def get_state(user_id: str, key: str) -> Optional[Any]:
    """Retrieve a single workspace state value."""
    conn = get_db_connection()
    row = conn.execute(
        "SELECT state_value FROM workspace_state WHERE user_id = ? AND state_key = ?",
        (user_id, key),
    ).fetchone()
    conn.close()

    if row:
        try:
            return json.loads(row["state_value"])
        except (json.JSONDecodeError, TypeError):
            return row["state_value"]
    return None


def get_state_by_category(user_id: str, category: str) -> Dict[str, Any]:
    """Retrieve all workspace state entries in a category."""
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT state_key, state_value FROM workspace_state "
        "WHERE user_id = ? AND category = ? ORDER BY updated_at DESC",
        (user_id, category),
    ).fetchall()
    conn.close()

    result: Dict[str, Any] = {}
    for row in rows:
        try:
            result[row["state_key"]] = json.loads(row["state_value"])
        except (json.JSONDecodeError, TypeError):
            result[row["state_key"]] = row["state_value"]
    return result


def get_full_workspace(user_id: str) -> Dict[str, Dict[str, Any]]:
    """Return the entire workspace state grouped by category."""
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT state_key, state_value, category FROM workspace_state "
        "WHERE user_id = ? ORDER BY category, updated_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()

    workspace: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        cat = row["category"]
        if cat not in workspace:
            workspace[cat] = {}
        try:
            workspace[cat][row["state_key"]] = json.loads(row["state_value"])
        except (json.JSONDecodeError, TypeError):
            workspace[cat][row["state_key"]] = row["state_value"]
    return workspace


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------

def set_state(
    user_id: str,
    key: str,
    value: Any,
    category: str = StateCategory.GENERAL,
) -> None:
    """Create or update a workspace state entry (UPSERT)."""
    state_id = str(uuid.uuid4())
    value_str = json.dumps(value) if not isinstance(value, str) else value

    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO workspace_state (id, user_id, state_key, state_value, category, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, state_key)
        DO UPDATE SET state_value = ?, category = ?, updated_at = ?
        """,
        (
            state_id, user_id, key, value_str, category, datetime.now(),
            value_str, category, datetime.now(),
        ),
    )
    conn.commit()
    conn.close()
    logger.info(f"📋 Workspace state set: {category}/{key} for user {user_id[:8]}...")


def delete_state(user_id: str, key: str) -> bool:
    """Remove a workspace state entry."""
    conn = get_db_connection()
    cursor = conn.execute(
        "DELETE FROM workspace_state WHERE user_id = ? AND state_key = ?",
        (user_id, key),
    )
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


# ---------------------------------------------------------------------------
# Mission helpers (convenience wrappers around the missions table)
# ---------------------------------------------------------------------------

def create_mission(
    user_id: str,
    title: str,
    description: str = "",
    level: str = "mission",
    parent_id: Optional[str] = None,
    priority: str = "Medium",
) -> str:
    """Create a new mission / objective / task entry."""
    mission_id = str(uuid.uuid4())
    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO missions (id, user_id, parent_id, level, title, description, priority, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (mission_id, user_id, parent_id, level, title, description, priority,
         datetime.now(), datetime.now()),
    )
    conn.commit()
    conn.close()
    logger.info(f"🎯 Mission created: '{title}' ({level}) for user {user_id[:8]}...")
    return mission_id


def get_active_missions(user_id: str) -> List[Dict[str, Any]]:
    """Return all active missions for a user."""
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM missions WHERE user_id = ? AND status = 'active' ORDER BY priority, created_at",
        (user_id,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_mission_progress(mission_id: str, progress: float, status: Optional[str] = None) -> None:
    """Update a mission's progress (0.0 – 1.0) and optionally its status."""
    conn = get_db_connection()
    if status:
        conn.execute(
            "UPDATE missions SET progress = ?, status = ?, updated_at = ?, completed_at = ? WHERE id = ?",
            (progress, status, datetime.now(),
             datetime.now() if status == "completed" else None,
             mission_id),
        )
    else:
        conn.execute(
            "UPDATE missions SET progress = ?, updated_at = ? WHERE id = ?",
            (progress, datetime.now(), mission_id),
        )
    conn.commit()
    conn.close()
