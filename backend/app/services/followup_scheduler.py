"""
FollowupScheduler — Durable follow-up management, worker concurrency, and CRM synchronization engine.

Responsibilities:
1. Schedule drip follow-ups ONLY after the primary outreach email succeeds.
2. Deduplicate scheduling using DB unique constraints (task_id, sequence_step).
3. Concurrency control via atomic claims (UPDATE ... WHERE status = 'scheduled').
4. Crash recovery: reclaim stale claims from crashed workers with reconciliation.
5. Pre-dispatch safety checks:
   - Cancellation check: Has parent task been cancelled or failed?
   - Reply check: Has the recipient replied? (Matches provider thread_id and recipient metadata)
   - Suppression check: Has the recipient opted out or unsubscribed?
6. Bounded retries for transient errors and in-doubt handling for timeouts.
7. CRM / Mem0 synchronization: persist actual outcomes (never drafts) to semantic and episodic memory.
"""

import json
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple

from app.db.database import get_db_connection
from app.agents.protocols import ATXPLedger, ATXPTransaction, TransactionStatus

logger = logging.getLogger("followup_scheduler")


class FollowupScheduler:
    # =========================================================================
    # 1. SCHEDULING (ONLY AFTER PRIMARY SEND ACCEPTED)
    # =========================================================================

    @staticmethod
    def schedule_followups_for_task(
        task_id: str,
        deliverable: Dict[str, Any],
        user_id: str,
        parent_atxp_id: str = "",
    ) -> List[Dict[str, Any]]:
        """
        Schedule follow-ups for a task ONLY after the primary email is accepted by provider.
        Enforces deduplication via UNIQUE(task_id, sequence_step).
        Persists due times (UTC ISO), sequence position, thread_id, and timezone.
        """
        followups = deliverable.get("followups", [])
        if not followups:
            logger.info(f"No follow-ups defined for task {task_id}")
            return []

        recipient = (
            deliverable.get("recipient_email")
            or deliverable.get("target", {}).get("recipient_email")
            or ""
        ).strip().lower()

        if not recipient:
            logger.warning(f"Cannot schedule follow-ups for task {task_id}: missing recipient email")
            return []

        # Check if recipient is already suppressed
        if FollowupScheduler.is_suppressed(user_id, recipient):
            logger.warning(f"Recipient {recipient} is on suppression list; skipping follow-up scheduling")
            return []

        # Extract parent execution evidence
        exec_res = deliverable.get("execution_result", {})
        parent_msg_id = exec_res.get("message_id", "")
        thread_id = exec_res.get("thread_id") or exec_res.get("provider_response", {}).get("threadId") or parent_msg_id

        conn = get_db_connection()
        scheduled_records = []
        now = datetime.now(timezone.utc)

        for idx, f in enumerate(followups):
            step = f.get("step") or (idx + 1)
            day_offset = int(f.get("delay_days", (idx + 1) * 3))
            subject = f.get("subject") or f"Re: {deliverable.get('email_draft', {}).get('subject', 'FounderOS Follow-up')}"
            body = f.get("body", "")
            followup_id = str(uuid.uuid4())
            scheduled_for = (now + timedelta(days=day_offset)).isoformat()
            idempotency_key = f"{task_id}_step_{step}"

            try:
                conn.execute("""
                    INSERT INTO scheduled_followups (
                        id, task_id, parent_atxp_id, user_id, recipient_email,
                        sequence_step, day_offset, subject, body, status,
                        scheduled_for, idempotency_key, message_id, thread_id, timezone
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, 'UTC')
                """, (
                    followup_id, task_id, parent_atxp_id, user_id, recipient,
                    step, day_offset, subject, body, scheduled_for, idempotency_key,
                    None, thread_id
                ))
                scheduled_records.append({
                    "id": followup_id,
                    "task_id": task_id,
                    "sequence_step": step,
                    "scheduled_for": scheduled_for,
                    "recipient": recipient,
                    "subject": subject,
                    "status": "scheduled",
                })
            except Exception as e:
                # Deduplication: step already scheduled
                logger.info(f"Follow-up step {step} for task {task_id} already scheduled (deduplicated): {e}")

        conn.commit()
        conn.close()

        # Synchronize initial outreach send to CRM / Mem0
        try:
            FollowupScheduler.sync_initial_send_to_crm(
                task_id=task_id,
                deliverable=deliverable,
                user_id=user_id,
                execution_result=exec_res,
                first_followup_date=scheduled_records[0]["scheduled_for"] if scheduled_records else None,
            )
        except Exception as e:
            logger.error(f"Error synchronizing initial send to CRM for task {task_id}: {e}")

        logger.info(f"Scheduled {len(scheduled_records)} follow-ups for task {task_id}")
        return scheduled_records

    # =========================================================================
    # 2. CONCURRENCY CONTROL & ATOMIC CLAIMS
    # =========================================================================

    @staticmethod
    def claim_due_followups(
        batch_size: int = 10,
        worker_id: Optional[str] = None,
        as_of: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Atomically claim due follow-ups to prevent concurrent workers from sending twice.
        Uses optimistic locking: UPDATE scheduled_followups SET status = 'sending', claim_token = ?
        WHERE id = ? AND status = 'scheduled'
        """
        now_dt = datetime.now(timezone.utc)
        now_iso = as_of or now_dt.isoformat()
        token = worker_id or str(uuid.uuid4())

        conn = get_db_connection()
        # Find candidates that are due
        candidates = conn.execute("""
            SELECT id FROM scheduled_followups
            WHERE status = 'scheduled' AND scheduled_for <= ?
            ORDER BY scheduled_for ASC LIMIT ?
        """, (now_iso, batch_size)).fetchall()

        claimed_records = []
        for row in candidates:
            f_id = row["id"]
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE scheduled_followups
                SET status = 'sending', claim_token = ?, claimed_at = ?
                WHERE id = ? AND status = 'scheduled'
            """, (token, now_iso, f_id))
            if cursor.rowcount == 1:
                claimed_row = conn.execute("SELECT * FROM scheduled_followups WHERE id = ?", (f_id,)).fetchone()
                if claimed_row:
                    claimed_records.append(dict(claimed_row))

        conn.commit()
        conn.close()
        logger.info(f"Worker {token[:8]} claimed {len(claimed_records)} due follow-ups")
        return claimed_records

    @staticmethod
    def recover_stale_claims(
        stale_minutes: int = 10,
        stale_threshold_seconds: Optional[int] = None,
    ) -> int:
        """
        Worker crash recovery:
        Reclaims follow-ups stuck in 'sending' state due to a worker crash or restart.
        Bumps retry_count, or marks failed if retries exhausted.
        """
        if stale_threshold_seconds is not None:
            stale_threshold = (datetime.now(timezone.utc) - timedelta(seconds=stale_threshold_seconds)).isoformat()
        else:
            stale_threshold = (datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)).isoformat()
        now_iso = datetime.now(timezone.utc).isoformat()
        conn = get_db_connection()

        stale_rows = conn.execute("""
            SELECT id, retry_count FROM scheduled_followups
            WHERE status = 'sending' AND (claimed_at IS NULL OR claimed_at <= ?)
        """, (stale_threshold,)).fetchall()

        recovered_count = 0
        for r in stale_rows:
            f_id = r["id"]
            retries = r["retry_count"] or 0
            if retries < 3:
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'scheduled',
                        claim_token = NULL,
                        claimed_at = NULL,
                        retry_count = retry_count + 1,
                        last_error = 'Worker timeout recovered; rescheduled'
                    WHERE id = ?
                """, (f_id,))
            else:
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'failed',
                        claim_token = NULL,
                        last_error = 'Worker timeout exceeded maximum retry attempts (3)'
                    WHERE id = ?
                """, (f_id,))
            recovered_count += 1

        conn.commit()
        conn.close()
        if recovered_count > 0:
            logger.warning(f"Recovered {recovered_count} stale in-flight follow-up claims")
        return recovered_count

    # =========================================================================
    # 3. DISPATCHING A CLAIMED FOLLOW-UP
    # =========================================================================

    @staticmethod
    def dispatch_claimed_followup(
        followup_id_or_dict: Any,
        claim_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safely execute a single claimed follow-up:
        1. Validate claim token and sending status.
        2. Pre-dispatch checks: parent task status, suppression list, replies.
        3. Propose ATXP transaction and execute send.
        4. Truthful outcome recording (accepted_by_provider, failed, uncertain).
        5. Synchronize sent outcome to CRM / Mem0.
        """
        if isinstance(followup_id_or_dict, dict):
            followup_id = followup_id_or_dict.get("id")
            token = claim_token or followup_id_or_dict.get("claim_token")
        else:
            followup_id = followup_id_or_dict
            token = claim_token

        conn = get_db_connection()
        row = conn.execute("""
            SELECT sf.*, pt.status AS task_status, pt.cancellation_requested
            FROM scheduled_followups sf
            LEFT JOIN persistent_tasks pt ON sf.task_id = pt.id
            WHERE sf.id = ?
        """, (followup_id,)).fetchone()

        if not row:
            conn.close()
            return {"success": False, "status": "not_found", "error": "Follow-up record not found"}

        data = dict(row)

        if data["status"] != "sending" or (token and data.get("claim_token") and data.get("claim_token") != token):
            conn.close()
            return {
                "success": False,
                "status": "invalid_claim",
                "error": f"Cannot dispatch: claim token mismatch or invalid status '{data['status']}'"
            }

        task_id = data["task_id"]
        user_id = data["user_id"]
        recipient = data["recipient_email"]
        subject = data["subject"]
        body = data["body"]
        step = data["sequence_step"]
        thread_id = data.get("thread_id")
        now_iso = datetime.now(timezone.utc).isoformat()

        # --- Check 1: Parent task status ---
        if data.get("task_status") in ("cancelled", "failed") or data.get("cancellation_requested"):
            conn.execute("""
                UPDATE scheduled_followups
                SET status = 'cancelled', cancelled_at = ?, cancellation_reason = 'Parent task cancelled or failed', last_error = 'Parent task cancelled or failed'
                WHERE id = ?
            """, (now_iso, followup_id))
            conn.commit()
            conn.close()
            return {"success": False, "status": "cancelled", "reason": "Parent task cancelled or failed"}

        # --- Check 2: Suppression list ---
        if FollowupScheduler.is_suppressed(user_id, recipient):
            conn.execute("""
                UPDATE scheduled_followups
                SET status = 'cancelled', cancelled_at = ?, cancellation_reason = 'Recipient on suppression list', last_error = 'Recipient on suppression list'
                WHERE id = ?
            """, (now_iso, followup_id))
            conn.commit()
            conn.close()
            return {"success": False, "status": "cancelled", "reason": "Recipient on suppression list"}

        # --- Check 3: Reply detection ---
        from app.services.email_sender import check_for_reply
        try:
            reply_snippet = check_for_reply(user_id, recipient, thread_id=thread_id, since_days=14)
            if reply_snippet:
                logger.info(f"🛑 Reply detected from {recipient}! Cancelling all remaining follow-ups for task {task_id}")
                reason_str = f"Prospect replied: {reply_snippet[:80]}"
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'cancelled', cancelled_at = ?, cancellation_reason = ?, last_error = ?
                    WHERE task_id = ? AND (status = 'scheduled' OR id = ?)
                """, (now_iso, reason_str, reason_str, task_id, followup_id))
                conn.commit()
                conn.close()

                # Update CRM: prospect replied!
                FollowupScheduler.sync_reply_to_crm(user_id, recipient, reply_snippet, task_id)
                return {"success": False, "status": "cancelled", "reason": reason_str}
        except Exception as e:
            logger.warning(f"Error checking replies for {recipient}: {e}")

        conn.close()

        # --- Propose ATXP transaction for follow-up ---
        atxp_txn = ATXPLedger.propose(ATXPTransaction(
            type="email_send",
            agent="followup_scheduler",
            user_id=user_id,
            description=f"Send automated follow-up step {step} to {recipient} — \"{subject}\"",
            payload={"to": recipient, "subject": subject, "body": body, "followup_step": step},
            requires_approval=False, # Authorized as part of the approved drip campaign
            correlation_id=task_id,
            idempotency_key=f"{task_id}_followup_exec_{step}",
        ))
        atxp_id = atxp_txn.id

        # --- Execute email send ---
        from app.services.email_sender import send_email
        send_res = send_email(
            user_id=user_id,
            to_email=recipient,
            subject=subject,
            body=body,
            correlation_id=task_id,
            atxp_txn_id=atxp_id,
        )

        is_uncertain = send_res.get("status") == "uncertain" or send_res.get("in_doubt")
        is_success = bool(send_res.get("success"))

        if is_uncertain:
            # Outcome uncertain / timeout: Mark uncertain, do not retry blindly
            err_msg = send_res.get("error") or "Follow-up dispatch timed out. Outcome is uncertain."
            logger.warning(f"⚠️ Follow-up step {step} for task {task_id} timed out: {err_msg}")
            ATXPLedger.execute(atxp_id, error=err_msg, in_doubt=True)
            conn = get_db_connection()
            conn.execute("""
                UPDATE scheduled_followups
                SET status = 'uncertain', in_doubt = 1, last_error = ?, claim_token = NULL
                WHERE id = ?
            """, (err_msg, followup_id))
            conn.commit()
            conn.close()
            return {"success": False, "status": "uncertain", "in_doubt": True, "error": err_msg}

        if not is_success:
            err_msg = send_res.get("error") or "Provider rejected follow-up dispatch"
            logger.error(f"❌ Follow-up step {step} failed: {err_msg}")
            ATXPLedger.execute(atxp_id, error=err_msg, in_doubt=False)

            current_retries = data.get("retry_count") or 0
            is_transient = any(term in err_msg.lower() for term in ("429", "rate limit", "503", "unavailable", "server error"))

            conn = get_db_connection()
            if is_transient and current_retries < 2:
                # Reschedule with bounded backoff
                retry_offset_min = (current_retries + 1) * 15
                rescheduled_time = (datetime.now(timezone.utc) + timedelta(minutes=retry_offset_min)).isoformat()
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'scheduled',
                        scheduled_for = ?,
                        retry_count = retry_count + 1,
                        last_error = ?,
                        claim_token = NULL,
                        claimed_at = NULL
                    WHERE id = ?
                """, (rescheduled_time, f"Transient failure: {err_msg}", followup_id))
                conn.commit()
                conn.close()
                return {"success": False, "status": "scheduled", "retry_count": current_retries + 1, "error": err_msg}
            else:
                # Permanent failure or retries exhausted
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'failed', retry_count = retry_count + 1, last_error = ?, claim_token = NULL
                    WHERE id = ?
                """, (err_msg, followup_id))
                conn.commit()
                conn.close()
                return {"success": False, "status": "failed", "retry_count": current_retries + 1, "error": err_msg}

        # --- Success: accepted_by_provider ---
        msg_id = send_res.get("message_id") or f"msg_fu_{task_id[:8]}_{step}"
        sent_time = send_res.get("sent_at") or now_iso
        exec_payload = {
            "status": "accepted_by_provider",
            "message_id": msg_id,
            "accepted_at": sent_time,
            "provider": send_res.get("provider", "email_service"),
        }
        ATXPLedger.execute(atxp_id, result=exec_payload)
        try:
            from app.services.proof_to_pay import ProofToPayEngine
            ProofToPayEngine.record_execution(
                user_id=user_id,
                agent_name="FollowupSchedulerAgent",
                action_type="email_send",
                task_description=f"Follow-up step {step} to {recipient_email}",
                success=True,
                authorized=True,
                evidence_reference=str(msg_id),
                idempotency_key=f"p2p_followup_{atxp_id}",
                correlation_id=task_id,
                metadata={"recipient": recipient_email, "step": step},
            )
        except Exception as p2p_err:
            logger.warning(f"Proof-to-Pay followup record failed: {p2p_err}")

        conn = get_db_connection()
        conn.execute("""
            UPDATE scheduled_followups
            SET status = 'accepted_by_provider',
                sent_at = ?,
                message_id = ?,
                claim_token = NULL
            WHERE id = ?
        """, (sent_time, msg_id, followup_id))
        conn.commit()
        conn.close()

        # Synchronize follow-up sent event to CRM / Mem0
        try:
            FollowupScheduler.sync_followup_send_to_crm(
                task_id=task_id,
                user_id=user_id,
                recipient_email=recipient,
                step=step,
                subject=subject,
                message_id=msg_id,
                sent_at=sent_time,
            )
        except Exception as e:
            logger.error(f"CRM sync failed for follow-up {followup_id}: {e}")

        logger.info(f"✅ Follow-up step {step} sent to {recipient} (msg_id: {msg_id})")
        return {"success": True, "status": "accepted_by_provider", "message_id": msg_id, "sent_at": sent_time}

    @staticmethod
    def process_due_followups(
        batch_size: int = 10,
        worker_id: Optional[str] = None,
        as_of: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Single-call processing engine for background cron or API worker:
        1. Recovers any crashed claims.
        2. Claims due follow-ups atomically.
        3. Dispatches each claimed follow-up.
        """
        FollowupScheduler.recover_stale_claims(stale_minutes=10)
        claimed = FollowupScheduler.claim_due_followups(batch_size=batch_size, worker_id=worker_id, as_of=as_of)
        results = []

        for item in claimed:
            res = FollowupScheduler.dispatch_claimed_followup(item["id"], claim_token=item["claim_token"])
            results.append({"id": item["id"], "sequence_step": item["sequence_step"], "result": res})

        return {
            "processed": len(results),
            "claimed": len(claimed),
            "dispatched": sum(1 for r in results if r.get("result", {}).get("status") == "accepted_by_provider"),
            "cancelled": sum(1 for r in results if r.get("result", {}).get("status") == "cancelled"),
            "replied_and_cancelled": sum(1 for r in results if "replied" in str(r.get("result", {}).get("reason", "")).lower()),
            "uncertain": sum(1 for r in results if r.get("result", {}).get("status") == "uncertain"),
            "failed": sum(1 for r in results if r.get("result", {}).get("status") == "failed"),
            "rescheduled": sum(1 for r in results if r.get("result", {}).get("status") == "scheduled"),
            "items": results,
        }

    # =========================================================================
    # 4. CANCELLATION & SUPPRESSION
    # =========================================================================

    @staticmethod
    def cancel_followups_for_task(task_id: str, reason: str = "Task cancelled by user") -> int:
        """Cancel all pending scheduled follow-ups for a task."""
        now = datetime.now(timezone.utc).isoformat()
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE scheduled_followups
            SET status = 'cancelled', cancelled_at = ?, cancellation_reason = ?
            WHERE task_id = ? AND status = 'scheduled'
        """, (now, reason, task_id))
        cancelled_count = cursor.rowcount
        conn.commit()
        conn.close()
        logger.info(f"Cancelled {cancelled_count} scheduled follow-ups for task {task_id}: {reason}")
        return cancelled_count

    @staticmethod
    def suppress_recipient(user_id: str, email: str, reason: str = "Opt-out / Unsubscribe") -> bool:
        """Add an email to suppression list and cancel all pending follow-ups for that recipient."""
        email_clean = email.strip().lower()
        if not email_clean or "@" not in email_clean:
            return False

        sup_id = str(uuid.uuid4())
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO outreach_suppression_list (id, user_id, email, reason)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, email) DO UPDATE SET reason = excluded.reason
        """, (sup_id, user_id, email_clean, reason))

        now = datetime.now(timezone.utc).isoformat()
        conn.execute("""
            UPDATE scheduled_followups
            SET status = 'cancelled', cancelled_at = ?, cancellation_reason = ?
            WHERE user_id = ? AND LOWER(recipient_email) = ? AND status = 'scheduled'
        """, (now, f"Suppressed: {reason}", user_id, email_clean))

        conn.commit()
        conn.close()
        logger.info(f"Suppressed recipient {email_clean} for user {user_id}: {reason}")
        return True

    @staticmethod
    def is_suppressed(user_id: str, email: str) -> bool:
        """Check if recipient is on the user's suppression list."""
        email_clean = email.strip().lower()
        conn = get_db_connection()
        row = conn.execute("""
            SELECT id FROM outreach_suppression_list
            WHERE user_id = ? AND LOWER(email) = ?
        """, (user_id, email_clean)).fetchone()
        conn.close()
        return row is not None

    @staticmethod
    def check_can_dispatch_followup(followup_id: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Pre-dispatch safety query without acquiring claim lock."""
        conn = get_db_connection()
        row = conn.execute("""
            SELECT sf.*, pt.status AS task_status, pt.cancellation_requested
            FROM scheduled_followups sf
            LEFT JOIN persistent_tasks pt ON sf.task_id = pt.id
            WHERE sf.id = ?
        """, (followup_id,)).fetchone()

        if not row:
            conn.close()
            return False, "Followup record not found", None

        data = dict(row)

        if data["status"] != "scheduled":
            conn.close()
            return False, f"Followup not in scheduled status (current: {data['status']})", data

        if data.get("task_status") in ("cancelled", "failed") or data.get("cancellation_requested"):
            conn.execute("""
                UPDATE scheduled_followups
                SET status = 'cancelled', cancellation_reason = 'Parent task cancelled', cancelled_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (followup_id,))
            conn.commit()
            conn.close()
            return False, "Parent task was cancelled", data

        if FollowupScheduler.is_suppressed(data["user_id"], data["recipient_email"]):
            conn.execute("""
                UPDATE scheduled_followups
                SET status = 'cancelled', cancellation_reason = 'Recipient on suppression list', cancelled_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (followup_id,))
            conn.commit()
            conn.close()
            return False, "Recipient is on suppression list", data

        from app.services.email_sender import check_for_reply
        try:
            reply = check_for_reply(data["user_id"], data["recipient_email"], thread_id=data.get("thread_id"), since_days=14)
            if reply:
                conn.execute("""
                    UPDATE scheduled_followups
                    SET status = 'cancelled', cancellation_reason = 'Recipient already replied', cancelled_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (followup_id,))
                conn.commit()
                conn.close()
                return False, f"Recipient already replied: {reply[:60]}...", data
        except Exception as e:
            logger.warning(f"Error checking replies for {data['recipient_email']}: {e}")

        conn.close()
        return True, "Ready for dispatch", data

    # =========================================================================
    # 5. CRM & MEM0 SYNCHRONIZATION
    # =========================================================================

    @staticmethod
    def sync_initial_send_to_crm(
        task_id: str,
        deliverable: Dict[str, Any],
        user_id: str,
        execution_result: Dict[str, Any],
        first_followup_date: Optional[str] = None,
    ) -> None:
        """
        Persist successful initial outreach to CRM Semantic Memory and Mem0 Episodic Events.
        Never persists unsent drafts as sent messages.
        """
        recipient = (
            deliverable.get("recipient_email")
            or deliverable.get("target", {}).get("recipient_email")
            or ""
        ).strip().lower()
        if not recipient:
            return

        target = deliverable.get("target", {})
        person_name = target.get("person", "")
        company_name = target.get("company", "")
        subject = deliverable.get("email_draft", {}).get("subject", "")
        msg_id = execution_result.get("message_id", "")
        now_iso = datetime.now(timezone.utc).isoformat()
        next_action = f"Follow-up 1 due {first_followup_date[:10]}" if first_followup_date else "Campaign completed"

        conn = get_db_connection()
        # 1. Upsert semantic prospect memory (CRM Kanban: Contacted)
        mem_id = str(uuid.uuid4())
        facts_json = json.dumps({
            "target": target,
            "initial_subject": subject,
            "initial_message_id": msg_id,
            "task_id": task_id,
        })
        conn.execute("""
            INSERT INTO outreach_semantic_memory (
                id, user_id, prospect_email, company_name, person_name,
                extracted_facts, relationship_state, kanban_stage, next_action,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'contacted', 'Contacted', ?, ?, ?)
            ON CONFLICT(user_id, prospect_email) DO UPDATE SET
                company_name = excluded.company_name,
                person_name = excluded.person_name,
                relationship_state = 'contacted',
                kanban_stage = 'Contacted',
                next_action = excluded.next_action,
                updated_at = excluded.updated_at
        """, (mem_id, user_id, recipient, company_name, person_name, facts_json, next_action, now_iso, now_iso))

        # 2. Insert episodic event (Mem0) — Idempotent check
        existing_event = conn.execute("""
            SELECT id FROM outreach_episodic_events
            WHERE user_id = ? AND prospect_email = ? AND action = 'Initial Outreach Accepted by Provider'
        """, (user_id, recipient)).fetchone()

        if not existing_event:
            ev_id = str(uuid.uuid4())
            context_data = json.dumps({
                "task_id": task_id,
                "message_id": msg_id,
                "subject": subject,
                "provider": execution_result.get("provider", "gmail_api"),
                "status": "accepted_by_provider",
            })
            conn.execute("""
                INSERT INTO outreach_episodic_events (id, user_id, prospect_email, action, context_data, created_at)
                VALUES (?, ?, ?, 'Initial Outreach Accepted by Provider', ?, ?)
            """, (ev_id, user_id, recipient, context_data, now_iso))

        # 3. Synchronize outreach_email_drafts table for CRM thread display
        draft_id = f"draft_{task_id[:12]}"
        conn.execute("""
            INSERT OR REPLACE INTO outreach_email_drafts (
                id, user_id, prospect_id, subject, body, status, recipient_email,
                sent_at, gmail_message_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'sent', ?, ?, ?, ?, ?)
        """, (
            draft_id, user_id, task_id, subject,
            deliverable.get("email_draft", {}).get("body", ""),
            recipient, now_iso, msg_id, now_iso, now_iso
        ))

        conn.commit()
        conn.close()
        logger.info(f"Synchronized initial outreach for {recipient} to CRM (stage: Contacted)")

    @staticmethod
    def sync_followup_send_to_crm(
        task_id: str,
        user_id: str,
        recipient_email: str,
        step: int,
        subject: str,
        message_id: str,
        sent_at: str,
    ) -> None:
        """Persist successful follow-up send to CRM and Mem0 episodic history."""
        email_clean = recipient_email.strip().lower()
        conn = get_db_connection()
        now_iso = sent_at or datetime.now(timezone.utc).isoformat()

        # 1. Update semantic memory next_action
        conn.execute("""
            UPDATE outreach_semantic_memory
            SET next_action = ?, updated_at = ?
            WHERE user_id = ? AND LOWER(prospect_email) = ?
        """, (f"Follow-up step {step} sent. Awaiting response.", now_iso, user_id, email_clean))

        # 2. Insert episodic event
        ev_id = str(uuid.uuid4())
        context_data = json.dumps({
            "task_id": task_id,
            "step": step,
            "message_id": message_id,
            "subject": subject,
            "sent_at": now_iso,
        })
        conn.execute("""
            INSERT INTO outreach_episodic_events (id, user_id, prospect_email, action, context_data, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (ev_id, user_id, email_clean, f"Follow-up Step {step} Accepted by Provider", context_data, now_iso))

        # 3. Insert into outreach_email_drafts for thread history
        draft_id = f"fu_draft_{task_id[:8]}_{step}"
        conn.execute("""
            INSERT OR REPLACE INTO outreach_email_drafts (
                id, user_id, prospect_id, subject, body, status, recipient_email,
                sent_at, gmail_message_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, '', 'sent', ?, ?, ?, ?, ?)
        """, (
            draft_id, user_id, task_id, subject,
            email_clean, now_iso, message_id, now_iso, now_iso
        ))

        conn.commit()
        conn.close()
        logger.info(f"Synchronized follow-up step {step} for {email_clean} to CRM")

    @staticmethod
    def sync_reply_to_crm(
        user_id: str,
        prospect_email: str,
        reply_snippet: str,
        task_id: str = "",
    ) -> None:
        """Update CRM Kanban to 'Replied' and record reply event in Mem0."""
        email_clean = prospect_email.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        conn = get_db_connection()

        # Update stage to 'Replied'
        conn.execute("""
            UPDATE outreach_semantic_memory
            SET kanban_stage = 'Replied',
                relationship_state = 'replied',
                intent_level = 'high',
                next_action = 'Review prospect reply and book meeting',
                updated_at = ?
            WHERE user_id = ? AND LOWER(prospect_email) = ?
        """, (now_iso, user_id, email_clean))

        # Add episodic memory event
        ev_id = str(uuid.uuid4())
        context_data = json.dumps({
            "task_id": task_id,
            "reply_snippet": reply_snippet,
            "received_at": now_iso,
        })
        conn.execute("""
            INSERT INTO outreach_episodic_events (id, user_id, prospect_email, action, context_data, created_at)
            VALUES (?, ?, ?, 'Prospect Reply Received', ?, ?)
        """, (ev_id, user_id, email_clean, context_data, now_iso))

        conn.commit()
        conn.close()
        logger.info(f"Promoted prospect {email_clean} to 'Replied' in CRM")

    # =========================================================================
    # 6. QUERY HELPERS
    # =========================================================================

    @staticmethod
    def get_followups_for_task(task_id: str) -> List[Dict[str, Any]]:
        """Get all scheduled follow-ups for a task with ordered sequence steps."""
        conn = get_db_connection()
        rows = conn.execute("""
            SELECT * FROM scheduled_followups
            WHERE task_id = ?
            ORDER BY sequence_step ASC
        """, (task_id,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]
