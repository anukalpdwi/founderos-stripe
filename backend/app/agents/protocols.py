"""
🔗 ACP: Agent Communication Protocol
⚡ ATXP: Agent Transaction & Execution Protocol

Two production-ready protocols that govern how agents in FounderOS talk to each
other (ACP) and how they execute real-world side-effects (ATXP).

ACP  — Defines the message envelope, routing, and handoff format.
ATXP — Defines transactional execution with rollback, audit, and confirmation.
"""

import uuid
import json
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List, Literal
from dataclasses import dataclass, field, asdict
from enum import Enum

logger = logging.getLogger("agent_protocols")


# =============================================================================
# ACP: Agent Communication Protocol
# =============================================================================

class AgentRole(str, Enum):
    """Every agent in the FounderOS constellation."""
    JARVIS = "jarvis"                   # Orchestrator
    RESEARCH = "research_agent"         # Deep Research / Scraping
    WRITER = "outreach_writer_agent"    # Email Drafting
    CRITIC = "critic_agent"             # Draft Evaluation
    VALIDATOR = "validator_agent"       # Security Firewall
    MARKETING = "marketing_agent"       # Content Generation
    SALES = "sales_agent"              # Lead Generation / Discovery
    COMPACTOR = "context_compactor"     # Memory Summarization
    EXECUTOR = "jarvis_executor"        # Deterministic Execution


class MessageType(str, Enum):
    """Types of inter-agent messages."""
    REQUEST = "request"         # Agent asks another to do work
    RESPONSE = "response"       # Agent returns results
    HANDOFF = "handoff"         # Agent transfers ownership of a task
    STATUS = "status"           # Progress update (for streaming)
    ERROR = "error"             # Something went wrong


@dataclass
class ACPMessage:
    """
    The standardized message envelope for all agent-to-agent communication.
    
    Every interaction between agents MUST use this format.
    This is what makes the system observable, debuggable, and auditable.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: str = MessageType.REQUEST.value
    from_agent: str = AgentRole.JARVIS.value
    to_agent: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)
    context: Dict[str, Any] = field(default_factory=dict)  # Shared state
    correlation_id: str = ""        # Links related messages in a pipeline
    parent_id: str = ""             # For reply chains
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    
    def to_dict(self) -> dict:
        return asdict(self)
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict())
    
    @classmethod
    def from_dict(cls, data: dict) -> "ACPMessage":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class ACPRouter:
    """
    Routes ACP messages between agents.
    
    In production, this could be backed by a message queue (Redis, RabbitMQ).
    For now, it's in-process with full logging for observability.
    """
    
    _message_log: List[Dict] = []
    
    @classmethod
    def send(cls, msg: ACPMessage) -> None:
        """Log and route an ACP message."""
        cls._message_log.append(msg.to_dict())
        logger.info(
            f"📨 ACP [{msg.type}] {msg.from_agent} → {msg.to_agent} "
            f"(correlation: {msg.correlation_id[:8] if msg.correlation_id else 'N/A'})"
        )
    
    @classmethod
    def create_handoff(
        cls,
        from_agent: str,
        to_agent: str,
        payload: dict,
        correlation_id: str = "",
        context: dict = None
    ) -> ACPMessage:
        """Create a standardized handoff message between agents."""
        msg = ACPMessage(
            type=MessageType.HANDOFF.value,
            from_agent=from_agent,
            to_agent=to_agent,
            payload=payload,
            context=context or {},
            correlation_id=correlation_id or str(uuid.uuid4())
        )
        cls.send(msg)
        return msg
    
    @classmethod
    def create_response(
        cls,
        from_agent: str,
        to_agent: str,
        payload: dict,
        parent_id: str = "",
        correlation_id: str = ""
    ) -> ACPMessage:
        """Create a response message."""
        msg = ACPMessage(
            type=MessageType.RESPONSE.value,
            from_agent=from_agent,
            to_agent=to_agent,
            payload=payload,
            parent_id=parent_id,
            correlation_id=correlation_id
        )
        cls.send(msg)
        return msg
    
    @classmethod
    def get_audit_log(cls, correlation_id: str = None, limit: int = 50) -> List[Dict]:
        """Get the message audit trail, optionally filtered by correlation."""
        if correlation_id:
            return [m for m in cls._message_log if m.get("correlation_id") == correlation_id][-limit:]
        return cls._message_log[-limit:]


# =============================================================================
# ATXP: Agent Transaction & Execution Protocol
# =============================================================================

class TransactionStatus(str, Enum):
    PENDING = "pending"
    EXECUTING = "executing"
    SUCCESS = "success"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    AWAITING_APPROVAL = "awaiting_approval"
    UNCERTAIN = "uncertain"


def compute_action_hash(
    recipient: str,
    subject: str,
    body: str,
    sender_account: str = "",
    draft_version: str = "v1"
) -> str:
    """
    Compute a deterministic canonical SHA-256 hash representing the exact external action.
    Binds: recipient, subject, body, sender account, and draft version.
    Any material change in these fields produces a different hash, invalidating prior approval.
    """
    import hashlib
    canonical_parts = [
        str(recipient or "").strip().lower(),
        str(subject or "").strip(),
        str(body or "").strip(),
        str(sender_account or "").strip().lower(),
        str(draft_version or "v1").strip(),
    ]
    canonical_str = "||".join(canonical_parts)
    return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()


@dataclass
class ATXPTransaction:
    """
    A real-world side-effect that an agent wants to execute.
    
    ATXP governs the lifecycle of actions that have consequences:
    - Sending an email
    - Posting to LinkedIn
    - Saving a prospect to the database
    - Scheduling a follow-up
    
    Every transaction is:
    1. Proposed (by an agent)
    2. Validated (by security checks)
    3. Approved (by HITL or auto-approval rules)
    4. Executed (deterministically)
    5. Audited (logged with full trace)
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: str = ""                      # "send_email", "post_linkedin", "save_prospect"
    agent: str = ""                     # Which agent proposed this
    user_id: str = ""
    status: str = TransactionStatus.PENDING.value
    payload: Dict[str, Any] = field(default_factory=dict)
    result: Dict[str, Any] = field(default_factory=dict)
    requires_approval: bool = True
    correlation_id: str = ""            # Links to ACP pipeline
    description: str = ""               # Human-readable summary
    idempotency_key: str = ""           # Prevents duplicate execution
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    executed_at: str = ""
    error: str = ""
    action_hash: str = ""
    approved_action_hash: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None
    
    def to_dict(self) -> dict:
        return asdict(self)


class ATXPLedger:
    """
    Transaction ledger — the single source of truth for all executed actions.
    Persisted to SQLite (atxp_transactions) and cached in memory.
    """
    
    _transactions: List[Dict] = []
    
    @classmethod
    def propose(cls, txn: Any = None, **kwargs) -> ATXPTransaction:
        """Register a new transaction proposal with idempotency check."""
        if txn is None:
            if "action_type" in kwargs and "type" not in kwargs:
                kwargs["type"] = kwargs.pop("action_type")
            txn = ATXPTransaction(**kwargs)
        elif isinstance(txn, dict):
            if "action_type" in txn and "type" not in txn:
                txn["type"] = txn.pop("action_type")
            txn = ATXPTransaction(**txn)

        # 1. Idempotency safeguard: return existing if idempotency_key matches
        if txn.idempotency_key:
            try:
                from app.db.database import get_db_connection
                conn = get_db_connection()
                row = conn.execute(
                    "SELECT * FROM atxp_transactions WHERE idempotency_key = ?",
                    (txn.idempotency_key,)
                ).fetchone()
                conn.close()
                if row:
                    logger.info(f"⚡ ATXP [IDEMPOTENT HIT] Transaction with key '{txn.idempotency_key}' already exists: {row['id']}")
                    import json
                    existing = ATXPTransaction(
                        id=row["id"],
                        type=row["type"],
                        agent=row["agent"],
                        user_id=row["user_id"],
                        status=row["status"],
                        payload=json.loads(row["payload"] or "{}"),
                        result=json.loads(row["result"] or "{}"),
                        requires_approval=bool(row["requires_approval"]),
                        description=row["description"] or "",
                        correlation_id=row["correlation_id"] or "",
                        idempotency_key=row["idempotency_key"] or "",
                        created_at=row["proposed_at"] or "",
                        executed_at=row["executed_at"] or "",
                        error=row["error"] or "",
                    )
                    return existing
            except Exception as e:
                logger.warning(f"Failed to check idempotency key in DB: {e}")

        # Compute deterministic action hash if not already computed
        if not txn.action_hash:
            to_addr = str(txn.payload.get("to") or txn.payload.get("recipient") or "")
            subj = str(txn.payload.get("subject") or "")
            body = str(txn.payload.get("body") or "")
            sender = str(txn.payload.get("from") or txn.user_id or "")
            txn.action_hash = compute_action_hash(to_addr, subj, body, sender)

        txn.status = TransactionStatus.PENDING.value
        cls._transactions.append(txn.to_dict())

        # Persist to SQLite
        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute("""
                INSERT OR REPLACE INTO atxp_transactions (
                    id, user_id, agent, type, payload, status, requires_approval,
                    description, result, error, correlation_id, idempotency_key,
                    action_hash, approved_action_hash, approved_by, approved_at, proposed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                txn.id,
                txn.user_id,
                txn.agent,
                txn.type,
                json.dumps(txn.payload),
                txn.status,
                1 if txn.requires_approval else 0,
                txn.description or f"{txn.type} by {txn.agent}",
                json.dumps(txn.result),
                txn.error,
                txn.correlation_id,
                txn.idempotency_key or None,
                txn.action_hash,
                txn.approved_action_hash,
                txn.approved_by,
                txn.approved_at,
                txn.created_at,
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning(f"Failed to persist ATXP transaction to DB: {e}")

        logger.info(
            f"⚡ ATXP [PROPOSED] {txn.type} by {txn.agent} "
            f"(txn: {txn.id[:8]}, approval_required: {txn.requires_approval})"
        )
        return txn

    @classmethod
    def approve(cls, txn_id: str, approved_by: str = "", action_hash: str = "") -> bool:
        """Mark a transaction as approved, binding approval to the exact action hash."""
        now_iso = datetime.now(timezone.utc).isoformat()
        target_hash = action_hash
        for t in cls._transactions:
            if t["id"] == txn_id:
                if not target_hash:
                    target_hash = t.get("action_hash", "")
                t["status"] = "approved"
                t["approved_action_hash"] = target_hash
                t["approved_by"] = approved_by
                t["approved_at"] = now_iso
                break

        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            if not target_hash:
                row = conn.execute("SELECT action_hash FROM atxp_transactions WHERE id = ?", (txn_id,)).fetchone()
                if row and row["action_hash"]:
                    target_hash = row["action_hash"]

            conn.execute(
                """UPDATE atxp_transactions 
                   SET status = 'approved', approved_action_hash = ?, approved_by = ?, approved_at = ?
                   WHERE id = ?""",
                (target_hash, approved_by, now_iso, txn_id)
            )
            conn.commit()
            conn.close()
            logger.info(f"⚡ ATXP [APPROVED] txn: {txn_id[:8]} (hash: {target_hash[:12] if target_hash else 'none'}, by: {approved_by})")
            return True
        except Exception as e:
            logger.error(f"Failed to approve ATXP transaction in DB: {e}")
            return False

    @classmethod
    def invalidate_approval(cls, txn_id: str, reason: str = "") -> bool:
        """Invalidate approval when deliverable material fields change."""
        for t in cls._transactions:
            if t["id"] == txn_id:
                t["status"] = TransactionStatus.PENDING.value
                t["approved_action_hash"] = ""
                t["approved_by"] = ""
                t["approved_at"] = ""
                break
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute("""
                UPDATE atxp_transactions
                SET status = 'pending',
                    approved_action_hash = '',
                    approved_by = '',
                    approved_at = ''
                WHERE id = ?
            """, (txn_id,))
            conn.commit()
            conn.close()
            logger.info(f"⚡ ATXP [APPROVAL INVALIDATED] txn: {txn_id[:8]} — reason: {reason}")
            return True
        except Exception as e:
            logger.error(f"Failed to invalidate ATXP approval in DB: {e}")
            return False

    @classmethod
    def execute(cls, txn_id: str, result: dict = None, error: str = None, in_doubt: bool = False) -> None:
        """Mark a transaction as executed or failed (Idempotent update)."""
        if in_doubt or (result and (result.get("status") == "uncertain" or result.get("in_doubt"))):
            new_status = TransactionStatus.UNCERTAIN.value
        elif error:
            new_status = TransactionStatus.FAILED.value
        else:
            new_status = TransactionStatus.SUCCESS.value
        exec_time = datetime.now(timezone.utc).isoformat()

        for t in cls._transactions:
            if t["id"] == txn_id:
                t["status"] = new_status
                if error:
                    t["error"] = error
                else:
                    t["result"] = result or {}
                t["executed_at"] = exec_time
                break

        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute("""
                UPDATE atxp_transactions
                SET status = ?, result = ?, error = ?, executed_at = ?
                WHERE id = ?
            """, (
                new_status,
                json.dumps(result or {}),
                error or "",
                exec_time,
                txn_id
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to update ATXP transaction execution in DB: {e}")

        logger.info(
            f"⚡ ATXP [{'SUCCESS' if not error else 'FAILED'}] "
            f"txn: {txn_id[:8]} — status: {new_status}"
        )

    @classmethod
    def get_transaction(cls, txn_id: str) -> Optional[Dict]:
        for t in cls._transactions:
            if t["id"] == txn_id:
                return t
        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            row = conn.execute(
                "SELECT * FROM atxp_transactions WHERE id = ?", (txn_id,)
            ).fetchone()
            conn.close()
            if row:
                t_dict = dict(row)
                t_dict["payload"] = json.loads(row["payload"] or "{}")
                t_dict["result"] = json.loads(row["result"] or "{}")
                return t_dict
        except Exception:
            pass
        return None

    @classmethod
    def get_pending(cls, user_id: str) -> List[Dict]:
        """Query actions currently awaiting approval."""
        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute("""
                SELECT * FROM atxp_transactions
                WHERE user_id = ? AND status IN ('pending', 'awaiting_approval') AND requires_approval = 1
                ORDER BY proposed_at DESC
            """, (user_id,)).fetchall()
            conn.close()
            results = []
            for r in rows:
                item = dict(r)
                item["payload"] = json.loads(r["payload"] or "{}")
                item["result"] = json.loads(r["result"] or "{}")
                results.append(item)
            return results
        except Exception as e:
            logger.warning(f"Failed to fetch pending transactions: {e}")
            return [t for t in cls._transactions if t.get("user_id") == user_id and t.get("status") in ("pending", "awaiting_approval")]

    @classmethod
    def get_user_transactions(cls, user_id: str, limit: int = 20) -> List[Dict]:
        """Get recent transactions for a user."""
        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute("""
                SELECT * FROM atxp_transactions
                WHERE user_id = ?
                ORDER BY proposed_at DESC
                LIMIT ?
            """, (user_id, limit)).fetchall()
            conn.close()
            if rows:
                results = []
                for r in rows:
                    item = dict(r)
                    item["payload"] = json.loads(r["payload"] or "{}")
                    item["result"] = json.loads(r["result"] or "{}")
                    results.append(item)
                return results
        except Exception:
            pass
        user_txns = [t for t in cls._transactions if t.get("user_id") == user_id]
        return user_txns[-limit:]

    @classmethod
    def get_audit_trail(cls, correlation_id: str) -> List[Dict]:
        """Get all transactions linked to a specific pipeline run."""
        try:
            import json
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute("""
                SELECT * FROM atxp_transactions
                WHERE correlation_id = ?
                ORDER BY proposed_at ASC
            """, (correlation_id,)).fetchall()
            conn.close()
            if rows:
                results = []
                for r in rows:
                    item = dict(r)
                    item["payload"] = json.loads(r["payload"] or "{}")
                    item["result"] = json.loads(r["result"] or "{}")
                    results.append(item)
                return results
        except Exception:
            pass
        return [t for t in cls._transactions if t.get("correlation_id") == correlation_id]


# =============================================================================
# CONVENIENCE FUNCTIONS — Used by Jarvis and sub-agents
# =============================================================================

def create_email_transaction(
    user_id: str,
    agent: str,
    to_email: str,
    subject: str,
    body: str,
    draft_id: str = "",
    correlation_id: str = ""
) -> ATXPTransaction:
    """Create a send-email transaction."""
    return ATXPLedger.propose(ATXPTransaction(
        type="send_email",
        agent=agent,
        user_id=user_id,
        payload={
            "to_email": to_email,
            "subject": subject,
            "body": body,
            "draft_id": draft_id
        },
        correlation_id=correlation_id,
        requires_approval=True
    ))


def create_linkedin_transaction(
    user_id: str,
    content: str,
    correlation_id: str = ""
) -> ATXPTransaction:
    """Create a LinkedIn post transaction."""
    return ATXPLedger.propose(ATXPTransaction(
        type="post_linkedin",
        agent=AgentRole.EXECUTOR.value,
        user_id=user_id,
        payload={"content": content},
        correlation_id=correlation_id,
        requires_approval=False  # Auto-approved when user says "post it"
    ))


def create_save_prospect_transaction(
    user_id: str,
    prospect_data: dict,
    correlation_id: str = ""
) -> ATXPTransaction:
    """Create a save-prospect transaction."""
    return ATXPLedger.propose(ATXPTransaction(
        type="save_prospect",
        agent=AgentRole.SALES.value,
        user_id=user_id,
        payload=prospect_data,
        correlation_id=correlation_id,
        requires_approval=False  # Auto-approved (just DB write)
    ))
