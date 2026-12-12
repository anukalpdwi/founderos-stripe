---
name: atxp-protocol
description: >
  Load when working on the ATXP ledger, transaction lifecycle, side-effect approval flows,
  LinkedIn posting, email sending, outreach execution, the "Post it" / "Send it" commands,
  pending actions queue, or any feature that executes an action on behalf of the founder.
---

# ATXP Protocol Skill

## File: backend/app/protocols/atxp.py

## Core principle

ATXP (Agent Transaction & Execution Protocol) ensures Jarvis NEVER takes
an irreversible action without a recorded transaction. Every side effect is:
  - Proposed first (PENDING)
  - Approved by founder OR auto-approved
  - Executed (SUCCESS or FAILED) with result logged

This prevents "ghost actions" — Jarvis claiming to have sent an email it didn't,
or sending an email the founder didn't review.

## Transaction lifecycle

```python
class ATXPStatus(str, Enum):
    PENDING   = "pending"    # proposed, awaiting approval or auto-exec
    APPROVED  = "approved"   # user said "post it" / "send it"
    EXECUTING = "executing"  # in-flight
    SUCCESS   = "success"    # completed
    FAILED    = "failed"     # errored (see error_log)
    CANCELLED = "cancelled"  # user said "cancel" or "don't send"

class ATXPTransaction(Base):
    __tablename__ = "atxp_transactions"
    id:             str          # UUID4
    user_id:        str
    action_type:    str          # "linkedin_post" | "email_send" | "linkedin_dm"
    payload:        dict         # full action data (content, recipient, platform)
    status:         ATXPStatus
    requires_approval: bool
    description:    str          # human-readable summary shown to founder
    result:         dict | None  # platform response on success
    error_log:      str | None   # error message on failure
    proposed_at:    datetime
    executed_at:    datetime | None
    correlation_id: str          # links to ACP message chain
```

## API pattern

```python
# 1. PROPOSE — always first
tx_id = await ATXPLedger.propose(
    user_id=user_id,
    action_type="email_send",
    payload={
        "to": "nick@tiptop.vc",
        "subject": "Following up on FounderOS-AI",
        "body": email_body,
    },
    requires_approval=True,
    description='Email to Nick Tippmann — "Following up on FounderOS-AI"',
    correlation_id=acp_correlation_id,
)

# 2. APPROVE — triggered when founder says "send it", "post it", "go ahead"
await ATXPLedger.approve(tx_id)

# 3. EXECUTE — jarvis_executor picks up approved transactions
await ATXPLedger.execute(tx_id)
# executor calls the actual service (linkedin_http.py, email_service.py)

# 4. Query pending — shown in UI as "Actions awaiting your approval"
pending = await ATXPLedger.get_pending(user_id=user_id)
```

## Execute intent — detecting "Post it" / "Send it"

When EXECUTE_PATTERNS match in Tier 1 intent classification:

```python
async def _handle_execute(self, user_id: str, message: str) -> str:
    pending = await ATXPLedger.get_pending(user_id=user_id)
    if not pending:
        return "No pending actions. What would you like me to do?"
    if len(pending) == 1:
        await ATXPLedger.approve(pending[0].id)
        await ATXPLedger.execute(pending[0].id)
        return f"Done — {pending[0].description}"
    # Multiple pending — clarify which one
    options = "\n".join(f"{i+1}. {tx.description}" for i, tx in enumerate(pending))
    return f"Which action do you want to execute?\n{options}"
```

## Frontend — pending actions UI

Show a "Pending actions" section above the chat input when ATXPLedger.get_pending() > 0.
Each pending item shows: description, type badge, "Approve" and "Cancel" buttons.
"Approve" fires: await ATXPLedger.approve(tx_id); await ATXPLedger.execute(tx_id)
"Cancel" fires: await ATXPLedger.cancel(tx_id)

This is the ATXP approval UI the founder sees — simple, not buried in settings.
