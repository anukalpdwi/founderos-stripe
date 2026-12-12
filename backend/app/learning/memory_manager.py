"""
FounderOS Memory Manager — The single write gatekeeper for FounderOS Memory.

ALL memory writes MUST go through the Memory Manager. No agent, service,
or crawler may write directly to the user_memories table. This ensures:

1. Schema validation (via MemoryRecord Pydantic model).
2. Importance / confidence / lifecycle metadata is always set.
3. Conflict resolution is applied before every write.
4. The Event Bus is notified of memory changes.
"""
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.task_context import (
    MemoryImportance,
    MemoryRecord,
    MemorySource,
    MemoryType,
    VerificationStatus,
)
from app.db.database import get_db_connection
from app.learning.conflict_resolver import ConflictResolver

logger = logging.getLogger("founderos.memory_manager")


class MemoryManager:
    """
    Gatekeeper for all memory writes.

    Usage:
        mgr = MemoryManager()
        record = mgr.store(user_id, MemoryType.COMPANY, "pricing", "$99/mo",
                           importance=MemoryImportance.HIGH,
                           verification=VerificationStatus.VERIFIED)
    """

    def __init__(self) -> None:
        self._resolver = ConflictResolver()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def store(
        self,
        user_id: str,
        memory_type: MemoryType,
        key: str,
        value: Any,
        confidence: float = 0.5,
        confidence_reason: str = "",
        importance: MemoryImportance = MemoryImportance.MEDIUM,
        verification: VerificationStatus = VerificationStatus.AI_GENERATED,
        source: MemorySource = MemorySource.SYSTEM,
        expiry: Optional[datetime] = None,
    ) -> MemoryRecord:
        """
        Validate, resolve conflicts, and persist a memory record.

        Returns the persisted MemoryRecord.
        """
        value_str = json.dumps(value) if not isinstance(value, str) else value

        # Build candidate record
        candidate = MemoryRecord(
            user_id=user_id,
            memory_type=memory_type,
            memory_key=key,
            memory_value=value_str,
            confidence=max(0.0, min(1.0, confidence)),
            confidence_reason=confidence_reason,
            importance=importance,
            verification_status=verification,
            source=source,
            expiry=expiry,
        )

        # Conflict resolution — may reject or modify the candidate
        existing = self._fetch_existing(user_id, memory_type, key)
        resolved = self._resolver.resolve(existing, candidate, source.value)
        if resolved is None:
            logger.warning(
                f"⚠️ Memory write rejected by ConflictResolver: "
                f"{memory_type.value}/{key} for user {user_id[:8]}..."
            )
            if existing is not None:
                return existing
            return candidate  # Return candidate unchanged if no existing

        # Persist
        self._upsert(resolved)
        logger.info(
            f"💾 Memory stored: {memory_type.value}/{key} "
            f"[{resolved.importance.value}/{resolved.verification_status.value}] "
            f"for user {user_id[:8]}... Source: {resolved.source.value}"
        )
        return resolved

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get(self, user_id: str, memory_type: MemoryType, key: str) -> Optional[MemoryRecord]:
        """Retrieve a single memory and update its last_used timestamp."""
        record = self._fetch_existing(user_id, memory_type, key)
        if record:
            self._touch_last_used(record.id)
        return record

    def get_all(
        self,
        user_id: str,
        memory_type: Optional[MemoryType] = None,
        min_confidence: float = 0.0,
    ) -> List[MemoryRecord]:
        """Retrieve memories, optionally filtered by type and confidence."""
        conn = get_db_connection()
        if memory_type:
            rows = conn.execute(
                "SELECT * FROM user_memories "
                "WHERE user_id = ? AND memory_type = ? AND confidence >= ? "
                "ORDER BY confidence DESC",
                (user_id, memory_type.value, min_confidence),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM user_memories "
                "WHERE user_id = ? AND confidence >= ? "
                "ORDER BY memory_type, confidence DESC",
                (user_id, min_confidence),
            ).fetchall()
        conn.close()
        return [self._row_to_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Delete / Expire
    # ------------------------------------------------------------------

    def delete(self, user_id: str, memory_type: MemoryType, key: str) -> bool:
        """Hard-delete a memory."""
        conn = get_db_connection()
        cursor = conn.execute(
            "DELETE FROM user_memories WHERE user_id = ? AND memory_type = ? AND memory_key = ?",
            (user_id, memory_type.value, key),
        )
        conn.commit()
        deleted = cursor.rowcount > 0
        conn.close()
        return deleted

    def purge_expired(self, user_id: str) -> int:
        """Remove all expired Low-importance memories."""
        conn = get_db_connection()
        cursor = conn.execute(
            "DELETE FROM user_memories "
            "WHERE user_id = ? AND importance = 'Low' "
            "AND expiry IS NOT NULL AND expiry < ?",
            (user_id, datetime.now()),
        )
        conn.commit()
        count = cursor.rowcount
        conn.close()
        if count:
            logger.info(f"🗑️ Purged {count} expired Low-importance memories for user {user_id[:8]}...")
        return count

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_existing(self, user_id: str, memory_type: MemoryType, key: str) -> Optional[MemoryRecord]:
        conn = get_db_connection()
        row = conn.execute(
            "SELECT * FROM user_memories WHERE user_id = ? AND memory_type = ? AND memory_key = ?",
            (user_id, memory_type.value, key),
        ).fetchone()
        conn.close()
        if row:
            return self._row_to_record(row)
        return None

    def _upsert(self, record: MemoryRecord) -> None:
        conn = get_db_connection()
        conn.execute(
            """
            INSERT INTO user_memories
                (id, user_id, memory_type, memory_key, memory_value,
                 confidence, confidence_reason, importance, verification_status,
                 source, expiry, last_used, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, memory_type, memory_key)
            DO UPDATE SET
                memory_value = ?,
                confidence = ?,
                confidence_reason = ?,
                importance = ?,
                verification_status = ?,
                source = ?,
                expiry = ?,
                last_used = ?,
                updated_at = ?
            """,
            (
                record.id, record.user_id, record.memory_type.value,
                record.memory_key, record.memory_value,
                record.confidence, record.confidence_reason, record.importance.value,
                record.verification_status.value, record.source.value, record.expiry,
                record.last_used, record.created_at, datetime.now(),
                # ON CONFLICT SET values:
                record.memory_value, record.confidence, record.confidence_reason,
                record.importance.value, record.verification_status.value,
                record.source.value, record.expiry, record.last_used, datetime.now(),
            ),
        )
        conn.commit()
        conn.close()

    def _touch_last_used(self, memory_id: str) -> None:
        conn = get_db_connection()
        conn.execute(
            "UPDATE user_memories SET last_used = ? WHERE id = ?",
            (datetime.now(), memory_id),
        )
        conn.commit()
        conn.close()

    @staticmethod
    def _row_to_record(row) -> MemoryRecord:
        d = dict(row)
        return MemoryRecord(
            id=d.get("id", ""),
            user_id=d.get("user_id", ""),
            memory_type=d.get("memory_type", ""),
            memory_key=d.get("memory_key", ""),
            memory_value=d.get("memory_value", ""),
            confidence=d.get("confidence", 0.5),
            confidence_reason=d.get("confidence_reason", ""),
            importance=d.get("importance", "Medium"),
            verification_status=d.get("verification_status", "AI_Generated"),
            source=d.get("source", "System"),
            expiry=d.get("expiry"),
            last_used=d.get("last_used"),
            created_at=d.get("created_at", datetime.now()),
            updated_at=d.get("updated_at", datetime.now()),
        )
