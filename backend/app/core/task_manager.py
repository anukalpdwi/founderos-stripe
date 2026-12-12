"""
Persistent Execution Engine (TaskManager) — Phase 3

Provides durable, recoverable task execution with:
- Strict lifecycle states (queued, running, waiting_for_approval, completed, failed, cancelled)
- Persisted step status, duration, and output summaries
- Disconnect-safe event recording and replay
- In-flight cancellation propagation
- Idempotency protection against duplicate runs
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, AsyncGenerator, Dict, List, Optional

from app.db.database import get_db_connection

logger = logging.getLogger("founderos.task_manager")


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class TaskEventType(str, Enum):
    TASK_STARTED = "task.started"
    STEP_STARTED = "step.started"
    STEP_COMPLETED = "step.completed"
    APPROVAL_REQUIRED = "approval.required"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    TASK_CANCELLED = "task.cancelled"
    HEARTBEAT = "heartbeat"


class TaskCancelledException(Exception):
    """Raised when an in-flight task operation is cancelled by the user."""
    pass


class PersistentTaskManager:
    """
    Central execution manager for durable FounderOS missions.
    """

    _active_async_tasks: Dict[str, asyncio.Task] = {}
    _event_subscribers: Dict[str, List[asyncio.Queue]] = {}

    @classmethod
    def create_task(
        cls,
        user_id: str,
        goal: str,
        task_type: str = "outreach",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a new persistent task with idempotency protection.
        """
        conn = get_db_connection()
        # 1. Idempotency Check
        if idempotency_key:
            existing = conn.execute(
                "SELECT * FROM persistent_tasks WHERE idempotency_key = ?",
                (idempotency_key,)
            ).fetchone()
            if existing:
                logger.info(f"⚡ TaskManager: Idempotent hit for key '{idempotency_key}' -> task {existing['id']}")
                conn.close()
                return cls.get_task(existing["id"])

        task_id = f"task_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()

        conn.execute("""
            INSERT INTO persistent_tasks (
                id, user_id, goal, task_type, status, is_degraded, progress,
                current_step, deliverable, error_message, cancellation_requested,
                retry_count, idempotency_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, 0.0, '', '{}', '', 0, 0, ?, ?, ?)
        """, (
            task_id,
            user_id,
            goal,
            task_type,
            TaskStatus.QUEUED.value,
            idempotency_key,
            now,
            now,
        ))
        conn.commit()
        conn.close()

        logger.info(f"📋 TaskManager: Created task {task_id} for user {user_id[:8]}... ('{goal[:40]}')")

        # Record initial event
        cls.record_event(task_id, TaskEventType.TASK_STARTED, {
            "task_id": task_id,
            "goal": goal,
            "task_type": task_type,
            "status": TaskStatus.QUEUED.value,
            "created_at": now,
        })

        return cls.get_task(task_id)

    @classmethod
    def register_async_task(cls, task_id: str, async_task: asyncio.Task) -> None:
        """Track in-flight asyncio Task for cancellation."""
        cls._active_async_tasks[task_id] = async_task

        def _cleanup(_):
            cls._active_async_tasks.pop(task_id, None)

        async_task.add_done_callback(_cleanup)

    @classmethod
    def is_cancelled(cls, task_id: str) -> bool:
        """Check if task has cancellation requested."""
        conn = get_db_connection()
        row = conn.execute(
            "SELECT cancellation_requested, status FROM persistent_tasks WHERE id = ?",
            (task_id,)
        ).fetchone()
        conn.close()
        if not row:
            return False
        return bool(row["cancellation_requested"]) or row["status"] == TaskStatus.CANCELLED.value

    @classmethod
    def request_cancellation(cls, task_id: str) -> bool:
        """
        Request immediate cancellation of a task.
        Halts the in-flight operation and marks state as cancelled.
        """
        conn = get_db_connection()
        row = conn.execute(
            "SELECT status FROM persistent_tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if not row:
            conn.close()
            return False

        if row["status"] in (TaskStatus.COMPLETED.value, TaskStatus.FAILED.value):
            conn.close()
            return False

        now = datetime.now(timezone.utc).isoformat()
        conn.execute("""
            UPDATE persistent_tasks
            SET cancellation_requested = 1, status = ?, updated_at = ?, completed_at = ?
            WHERE id = ?
        """, (TaskStatus.CANCELLED.value, now, now, task_id))
        conn.commit()
        conn.close()

        # Emit cancellation event
        cls.record_event(task_id, TaskEventType.TASK_CANCELLED, {
            "task_id": task_id,
            "status": TaskStatus.CANCELLED.value,
            "message": "Task cancelled by user request",
            "cancelled_at": now,
        })

        # Cancel active background asyncio task if running
        active_task = cls._active_async_tasks.get(task_id)
        if active_task and not active_task.done():
            logger.info(f"🛑 TaskManager: Cancelling running asyncio task for {task_id}")
            active_task.cancel()

        return True

    @classmethod
    def start_step(cls, task_id: str, step_number: int, step_name: str) -> str:
        """
        Mark a step as started. Raises TaskCancelledException if task is cancelled.
        """
        if cls.is_cancelled(task_id):
            raise TaskCancelledException(f"Task {task_id} was cancelled before starting step '{step_name}'.")

        step_id = f"step_{task_id}_{step_number}"
        now = datetime.now(timezone.utc).isoformat()

        conn = get_db_connection()
        conn.execute("""
            INSERT OR REPLACE INTO persistent_task_steps (
                id, task_id, step_number, step_name, status, started_at, completed_at,
                duration_sec, output_summary, error_log
            ) VALUES (?, ?, ?, ?, ?, ?, NULL, 0.0, '', '')
        """, (
            step_id,
            task_id,
            step_number,
            step_name,
            StepStatus.RUNNING.value,
            now,
        ))

        # Update task state
        conn.execute("""
            UPDATE persistent_tasks
            SET status = ?, current_step = ?, updated_at = ?
            WHERE id = ? AND cancellation_requested = 0
        """, (TaskStatus.RUNNING.value, step_name, now, task_id))

        conn.commit()
        conn.close()

        cls.record_event(task_id, TaskEventType.STEP_STARTED, {
            "task_id": task_id,
            "step_number": step_number,
            "step_name": step_name,
            "status": StepStatus.RUNNING.value,
            "started_at": now,
        })

        return step_id

    @classmethod
    def complete_step(
        cls,
        task_id: str,
        step_number: int,
        output_summary: str = "",
        duration_sec: float = 0.0,
    ) -> None:
        """Mark a step as completed."""
        step_id = f"step_{task_id}_{step_number}"
        now = datetime.now(timezone.utc).isoformat()

        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_task_steps
            SET status = ?, completed_at = ?, duration_sec = ?, output_summary = ?
            WHERE id = ?
        """, (
            StepStatus.COMPLETED.value,
            now,
            round(duration_sec, 3),
            output_summary[:500],
            step_id,
        ))
        conn.commit()
        conn.close()

        cls.record_event(task_id, TaskEventType.STEP_COMPLETED, {
            "task_id": task_id,
            "step_number": step_number,
            "status": StepStatus.COMPLETED.value,
            "duration_sec": round(duration_sec, 3),
            "output_summary": output_summary[:200],
            "completed_at": now,
        })

    @classmethod
    def fail_step(cls, task_id: str, step_number: int, error_log: str = "") -> None:
        """Mark a step as failed."""
        step_id = f"step_{task_id}_{step_number}"
        now = datetime.now(timezone.utc).isoformat()

        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_task_steps
            SET status = ?, completed_at = ?, error_log = ?
            WHERE id = ?
        """, (
            StepStatus.FAILED.value,
            now,
            error_log[:1000],
            step_id,
        ))
        conn.commit()
        conn.close()

    @classmethod
    def complete_task(
        cls,
        task_id: str,
        deliverable: Dict[str, Any],
        is_degraded: bool = False,
        requires_approval: bool = False,
    ) -> None:
        """
        Mark task as completed or waiting_for_approval.
        Saves structured deliverable payload.
        """
        if cls.is_cancelled(task_id):
            return

        final_status = TaskStatus.WAITING_FOR_APPROVAL.value if requires_approval else TaskStatus.COMPLETED.value
        now = datetime.now(timezone.utc).isoformat()

        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_tasks
            SET status = ?, deliverable = ?, is_degraded = ?, progress = 100.0,
                updated_at = ?, completed_at = ?
            WHERE id = ?
        """, (
            final_status,
            json.dumps(deliverable),
            1 if is_degraded else 0,
            now,
            now,
            task_id,
        ))
        conn.commit()
        conn.close()

        event_type = TaskEventType.APPROVAL_REQUIRED if requires_approval else TaskEventType.TASK_COMPLETED
        cls.record_event(task_id, event_type, {
            "task_id": task_id,
            "status": final_status,
            "is_degraded": is_degraded,
            "requires_approval": requires_approval,
            "deliverable": deliverable,
            "completed_at": now,
        })

        logger.info(f"✨ TaskManager: Task {task_id} marked as {final_status} (degraded={is_degraded})")

    @classmethod
    def fail_task(cls, task_id: str, error_message: str) -> None:
        """Mark task as failed with transparent error message."""
        if cls.is_cancelled(task_id):
            return

        now = datetime.now(timezone.utc).isoformat()
        conn = get_db_connection()
        conn.execute("""
            UPDATE persistent_tasks
            SET status = ?, error_message = ?, updated_at = ?, completed_at = ?
            WHERE id = ?
        """, (
            TaskStatus.FAILED.value,
            error_message[:1000],
            now,
            now,
            task_id,
        ))
        conn.commit()
        conn.close()

        cls.record_event(task_id, TaskEventType.TASK_FAILED, {
            "task_id": task_id,
            "status": TaskStatus.FAILED.value,
            "error_message": error_message,
            "failed_at": now,
        })

        logger.error(f"❌ TaskManager: Task {task_id} failed: {error_message[:120]}")

    @classmethod
    def record_event(cls, task_id: str, event_type: TaskEventType, payload: Dict[str, Any]) -> str:
        """
        Record a structured event into persistent storage and notify live SSE subscribers.
        """
        event_id = f"evt_{task_id}_{int(time.time() * 1000)}"
        now = datetime.now(timezone.utc).isoformat()
        payload_str = json.dumps(payload)

        try:
            conn = get_db_connection()
            conn.execute("""
                INSERT INTO persistent_task_events (task_id, event_id, event_type, payload, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (task_id, event_id, event_type.value, payload_str, now))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning(f"Failed to persist event to DB: {e}")

        # Broadcast to active SSE listeners for this task
        event_msg = {
            "id": event_id,
            "event": event_type.value,
            "data": payload,
            "timestamp": now,
        }
        subscribers = cls._event_subscribers.get(task_id, [])
        for queue in list(subscribers):
            try:
                queue.put_nowait(event_msg)
            except Exception:
                pass

        return event_id

    @classmethod
    def get_events_after(cls, task_id: str, last_event_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Fetch historical events for SSE reconnection replay.
        """
        conn = get_db_connection()
        if last_event_id:
            # Find the ID of the last event
            row = conn.execute(
                "SELECT id FROM persistent_task_events WHERE task_id = ? AND event_id = ?",
                (task_id, last_event_id)
            ).fetchone()
            if row:
                min_id = row["id"]
                rows = conn.execute("""
                    SELECT event_id, event_type, payload, created_at
                    FROM persistent_task_events
                    WHERE task_id = ? AND id > ?
                    ORDER BY id ASC
                """, (task_id, min_id)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT event_id, event_type, payload, created_at
                    FROM persistent_task_events
                    WHERE task_id = ?
                    ORDER BY id ASC
                """, (task_id,)).fetchall()
        else:
            rows = conn.execute("""
                SELECT event_id, event_type, payload, created_at
                FROM persistent_task_events
                WHERE task_id = ?
                ORDER BY id ASC
            """, (task_id,)).fetchall()
        conn.close()

        events = []
        for r in rows:
            events.append({
                "id": r["event_id"],
                "event": r["event_type"],
                "data": json.loads(r["payload"] or "{}"),
                "timestamp": r["created_at"],
            })
        return events

    @classmethod
    def get_task(cls, task_id: str) -> Optional[Dict[str, Any]]:
        """Fetch task details, steps, and deliverables."""
        conn = get_db_connection()
        row = conn.execute(
            "SELECT * FROM persistent_tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if not row:
            conn.close()
            return None

        task_data = dict(row)
        task_data["is_degraded"] = bool(task_data["is_degraded"])
        task_data["cancellation_requested"] = bool(task_data["cancellation_requested"])
        try:
            task_data["deliverable"] = json.loads(task_data["deliverable"] or "{}")
        except Exception:
            task_data["deliverable"] = {}

        # Fetch steps
        step_rows = conn.execute("""
            SELECT * FROM persistent_task_steps
            WHERE task_id = ?
            ORDER BY step_number ASC
        """, (task_id,)).fetchall()
        task_data["steps"] = [dict(s) for s in step_rows]

        conn.close()
        return task_data

    @classmethod
    def list_tasks(cls, user_id: str, limit: int = 30) -> List[Dict[str, Any]]:
        """List tasks for a user ordered by recency."""
        conn = get_db_connection()
        rows = conn.execute("""
            SELECT * FROM persistent_tasks
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()
        conn.close()

        tasks = []
        for r in rows:
            t = dict(r)
            t["is_degraded"] = bool(t["is_degraded"])
            t["cancellation_requested"] = bool(t["cancellation_requested"])
            try:
                t["deliverable"] = json.loads(t["deliverable"] or "{}")
            except Exception:
                t["deliverable"] = {}
            tasks.append(t)
        return tasks

    @classmethod
    async def subscribe_events(
        cls,
        task_id: str,
        last_event_id: Optional[str] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Yields SSE formatted events for a task, replaying past events first.
        """
        queue: asyncio.Queue = asyncio.Queue()
        cls._event_subscribers.setdefault(task_id, []).append(queue)

        try:
            # 1. Replay missed/past events
            past_events = cls.get_events_after(task_id, last_event_id)
            for pe in past_events:
                yield pe

            # 2. Check if task is already terminal
            task = cls.get_task(task_id)
            if task and task["status"] in (TaskStatus.COMPLETED.value, TaskStatus.FAILED.value, TaskStatus.CANCELLED.value):
                # We already yielded all events, no need to wait forever
                return

            # 3. Stream live events with periodic heartbeat
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield event
                    if event.get("event") in (
                        TaskEventType.TASK_COMPLETED.value,
                        TaskEventType.TASK_FAILED.value,
                        TaskEventType.TASK_CANCELLED.value,
                    ):
                        break
                except asyncio.TimeoutError:
                    # Heartbeat keeps client connection alive
                    yield {
                        "id": f"hb_{int(time.time())}",
                        "event": TaskEventType.HEARTBEAT.value,
                        "data": {"status": "alive", "timestamp": datetime.now(timezone.utc).isoformat()},
                    }
                    task = cls.get_task(task_id)
                    if task and task["status"] in (TaskStatus.COMPLETED.value, TaskStatus.FAILED.value, TaskStatus.CANCELLED.value):
                        break
        finally:
            subs = cls._event_subscribers.get(task_id, [])
            if queue in subs:
                subs.remove(queue)
            if not subs:
                cls._event_subscribers.pop(task_id, None)


# Global singleton
task_manager = PersistentTaskManager()
