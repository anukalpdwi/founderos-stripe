"""
Background Scheduler Service for Auto-Posting

Uses APScheduler to run jobs every minute, checking for posts due
and publishing them automatically to connected platforms.

Features:
- Auto-publish at scheduled times
- Retry failed posts (max 3 attempts)
- Discord, Instagram, Facebook, YouTube support
"""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from datetime import datetime, timedelta
import sqlite3
import json
import logging
from typing import Optional

from app.db.database import get_db_connection, DB_PATH
from app.services.content_publisher import publisher, PlatformCredentials

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("scheduler")

# Global scheduler instance
scheduler: Optional[AsyncIOScheduler] = None


def get_due_posts():
    """Fetch all posts that are due for publishing."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Use UTC for consistent comparison with ISO timestamps from frontend
    from datetime import timezone
    now_utc = datetime.now(timezone.utc).isoformat()
    
    cursor.execute("""
        SELECT * FROM scheduled_posts 
        WHERE status = 'pending' 
        AND scheduled_time <= ?
        AND retry_count < 3
        ORDER BY scheduled_time ASC
        LIMIT 10
    """, (now_utc,))
    
    posts = cursor.fetchall()
    conn.close()
    
    return [dict(post) for post in posts]


def get_account_credentials(user_id: str, platform: str) -> Optional[PlatformCredentials]:
    """Get OAuth credentials for a user's connected platform."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT * FROM connected_accounts 
        WHERE user_id = ? AND platform = ? AND is_active = 1
    """, (user_id, platform))
    
    account = cursor.fetchone()
    conn.close()
    
    if not account:
        return None
    
    account = dict(account)
    
    return PlatformCredentials(
        platform=account["platform"],
        access_token=account.get("access_token", ""),
        refresh_token=account.get("refresh_token"),
        expires_at=account.get("expires_at"),
        page_id=account.get("page_id"),
        channel_id=account.get("channel_id"),
        webhook_url=account.get("webhook_url"),
        author_urn=account.get("page_id") if account["platform"] == "linkedin" else None  # LinkedIn stores author_urn in page_id
    )


def update_post_status(post_id: str, status: str, error: Optional[str] = None):
    """Update the status of a scheduled post."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if status == "published":
        cursor.execute("""
            UPDATE scheduled_posts 
            SET status = ?, published_at = ?, error_message = NULL
            WHERE id = ?
        """, (status, datetime.now().isoformat(), post_id))
    elif status == "failed":
        cursor.execute("""
            UPDATE scheduled_posts 
            SET status = 'pending', error_message = ?, retry_count = retry_count + 1
            WHERE id = ?
        """, (error, post_id))
        
        # Check if max retries reached
        cursor.execute("SELECT retry_count FROM scheduled_posts WHERE id = ?", (post_id,))
        result = cursor.fetchone()
        if result and result["retry_count"] >= 3:
            cursor.execute("""
                UPDATE scheduled_posts 
                SET status = 'failed'
                WHERE id = ?
            """, (post_id,))
    else:
        cursor.execute("""
            UPDATE scheduled_posts 
            SET status = ?
            WHERE id = ?
        """, (status, post_id))
    
    conn.commit()
    conn.close()


async def publish_post(post: dict):
    """Publish a single post to all its target platforms."""
    try:
        platforms = json.loads(post["platforms"]) if isinstance(post["platforms"], str) else post["platforms"]
        if isinstance(platforms, str):
            platforms = [platforms]
    except (json.JSONDecodeError, TypeError):
        platforms = []
        logger.warning(f"Invalid platforms JSON for post {post['id']}")

    
    logger.info(f"📤 Publishing post {post['id']} to {platforms}")
    
    all_success = True
    errors = []
    
    for platform in platforms:
        try:
            # Get credentials for this platform
            credentials = get_account_credentials(post["user_id"], platform)
            
            # Skip credentials check for platforms that use browser automation
            if not credentials and platform not in ["discord", "linkedin"]:
                errors.append(f"{platform}: No connected account")
                all_success = False
                continue
            
            # Publish based on platform
            if platform == "discord":
                # Discord uses webhook URL directly
                if credentials and credentials.webhook_url:
                    result = await publisher.publish(
                        platform="discord",
                        webhook_url=credentials.webhook_url,
                        content=post["content"]
                    )
                else:
                    errors.append(f"{platform}: No webhook configured")
                    all_success = False
                    continue
                    
            elif platform in ["instagram", "facebook"]:
                result = await publisher.publish(
                    platform=platform,
                    credentials=credentials,
                    content=post["content"],
                    image_url=post.get("image_url")
                )
                
            elif platform == "youtube":
                # YouTube requires video - skip for now if no video
                logger.info(f"Skipping YouTube - requires video file")
                continue
            
            elif platform == "linkedin":
                # LinkedIn via browser automation (no API required)
                from app.services.linkedin_automation import linkedin_automation
                
                success, message = await linkedin_automation.post(
                    content=post["content"],
                    headless=True  # Run in background for scheduled posts
                )
                
                if success:
                    result = type('Result', (), {'success': True, 'error': None})()
                else:
                    result = type('Result', (), {'success': False, 'error': message})()
                
            else:
                # X handled via Chrome Extension
                logger.info(f"Skipping {platform} - requires Chrome Extension")
                continue
            
            if not result.success:
                errors.append(f"{platform}: {result.error}")
                all_success = False
                
        except Exception as e:
            logger.error(f"Error publishing to {platform}: {e}")
            errors.append(f"{platform}: {str(e)}")
            all_success = False
    
    # Update post status
    if all_success:
        update_post_status(post["id"], "published")
        logger.info(f"✅ Post {post['id']} published successfully!")
    else:
        error_msg = "; ".join(errors)
        update_post_status(post["id"], "failed", error_msg)
        logger.warning(f"⚠️ Post {post['id']} had errors: {error_msg}")


async def check_and_publish():
    """Main scheduler job - runs every minute."""
    try:
        due_posts = get_due_posts()
        
        if not due_posts:
            return
        
        logger.info(f"⏰ Found {len(due_posts)} posts due for publishing")
        
        for post in due_posts:
            await publish_post(post)
            
    except Exception as e:
        logger.error(f"Scheduler error: {e}")


async def check_and_send_scheduled_emails():
    """Check for scheduled outreach emails that are due for sending."""
    try:
        from app.services.email_outreach_service import ApprovalQueue, EpisodicMemory
        from app.services.email_sender import send_email
        
        due_drafts = ApprovalQueue.get_scheduled_due()
        if not due_drafts:
            return
        
        logger.info(f"📧 Found {len(due_drafts)} scheduled emails due for sending")
        
        for draft in due_drafts:
            recipient = draft.get("recipient_email")
            if not recipient:
                logger.warning(f"Skipping draft {draft['id']} — no recipient email")
                continue
            
            result = send_email(
                user_id=draft["user_id"],
                to_email=recipient,
                subject=draft["subject"],
                body=draft["body"],
                correlation_id=draft.get("id", ""),
                agent="scheduler"
            )
            
            if result["success"]:
                ApprovalQueue.mark_sent(draft["id"], result["message_id"], recipient)
                EpisodicMemory.log_sent_event(
                    user_id=draft["user_id"],
                    draft_id=draft["id"],
                    recipient_email=recipient,
                    subject=draft["subject"]
                )
                
                # Phase 3: Schedule Wake Job for Bump Email in 3 days
                from app.services.email_outreach_service import Mem0
                import datetime
                wake_time = (datetime.datetime.utcnow() + datetime.timedelta(days=3)).isoformat()
                Mem0.update_relationship_state(
                    user_id=draft["user_id"],
                    prospect_email=recipient,
                    state=f"Scheduled email sent '{draft['subject']}'. Awaiting reply.",
                    next_action="Bump Email",
                    wake_at=wake_time
                )
                
                logger.info(f"✅ Scheduled email sent: {draft['subject'][:30]}... → {recipient}")
            else:
                # Mark as failed in DB for UI visibility
                ApprovalQueue.mark_failed(draft["id"], result["error"] or "Unknown error")
                logger.error(f"❌ Failed to send scheduled email {draft['id']}: {result['error']}")
    except Exception as e:
        logger.error(f"Email scheduler error: {e}")


async def check_and_process_wake_jobs():
    """
    Phase 3 Durable Execution: Sleep/Wake Cycle Supervisor.
    
    Enhanced with Revenue Agent behavioral follow-up rules:
    - No reply + 0 clicks → Rewrite subject line (low engagement)
    - No reply + clicks → Escalate as high-intent (they're interested but hesitant)
    - Reply → Halt campaign, classify intent, update CRM
    """
    try:
        from app.db.database import get_db_connection
        from app.services.email_outreach_service import Mem0
        import asyncio
        import json
        
        now = datetime.utcnow().isoformat()
        conn = get_db_connection()
        rows = conn.execute(
            """SELECT * FROM outreach_semantic_memory 
               WHERE wake_scheduled_at <= ? AND next_action IS NOT NULL
               ORDER BY wake_scheduled_at ASC""",
            (now,)
        ).fetchall()
        conn.close()
        
        if not rows:
            return
            
        logger.info(f"🕰️ Waking up {len(rows)} follow-up workflows from Sleep state")
        
        for r in rows:
            prospect = dict(r)
            user_id = prospect["user_id"]
            prospect_email = prospect["prospect_email"]
            action = prospect["next_action"]
            
            logger.info(f"Wake Job: Executing {action} for {prospect_email}")
            
            # 1. Clear the wake job so it doesn't trigger twice
            conn = get_db_connection()
            conn.execute(
                "UPDATE outreach_semantic_memory SET wake_scheduled_at = NULL, next_action = NULL WHERE id = ?",
                (prospect["id"],)
            )
            conn.commit()
            conn.close()
            
            # 2. Check for replies via Gmail API
            from app.services.email_sender import check_for_reply
            reply_snippet = check_for_reply(user_id, prospect_email)
            
            if reply_snippet:
                # Pipe into Deep Reply Classifier Agent
                from app.deepagents.reply_classifier_agent import classify_reply
                analysis = await classify_reply(reply_snippet)
                
                # Log reply event
                Mem0.log_episodic_event(
                    user_id, 
                    prospect_email, 
                    f"Received Reply: {analysis.intent}", 
                    {
                        "note": "Prospect replied.", 
                        "snippet": reply_snippet,
                        "analysis": analysis.model_dump()
                    }
                )
                
                # === CRM AUTOMATION ===
                if analysis.intent in ("interested", "meeting_request"):
                    logger.info(f"🤝 Positive reply from {prospect_email} ({analysis.intent}). Triggering Meeting Scheduler...")
                    try:
                        from app.services.meeting_scheduler import handle_positive_reply
                        company_name = prospect.get("company_name", "Unknown")
                        person_name = prospect.get("person_name", "Unknown")
                        meeting_result = await handle_positive_reply(
                            user_id=user_id,
                            prospect_email=prospect_email,
                            prospect_name=person_name,
                            company_name=company_name,
                            reply_snippet=reply_snippet,
                            intent=analysis.intent
                        )
                        logger.info(f"✅ Meeting proposal auto-drafted for {prospect_email}: {meeting_result.get('draft_id', 'N/A')}")
                    except Exception as meet_err:
                        logger.error(f"Meeting scheduler failed for {prospect_email}: {meet_err}")
                        Mem0.update_relationship_state(
                            user_id=user_id,
                            prospect_email=prospect_email,
                            state="High Intent - Needs Meeting",
                            kanban_stage="Replied"
                        )
                else:
                    from app.services.meeting_scheduler import get_crm_progression
                    progression = get_crm_progression(analysis.intent)
                    
                    Mem0.update_relationship_state(
                        user_id=user_id,
                        prospect_email=prospect_email,
                        state=progression["relationship_state"],
                        kanban_stage=progression["kanban_stage"]
                    )
                
                # Cancel any pending scheduled follow-ups since they replied!
                try:
                    conn = get_db_connection()
                    conn.execute(
                        "UPDATE outreach_email_drafts SET status = 'canceled' WHERE recipient_email = ? AND status = 'scheduled'",
                        (prospect_email,)
                    )
                    conn.commit()
                    conn.close()
                    logger.info(f"🛑 Canceled scheduled follow-ups for {prospect_email} due to reply.")
                except Exception as e:
                    logger.warning(f"Failed to cancel scheduled drafts: {e}")
                
                logger.info(f"Reply processed: {prospect_email} ({analysis.intent}). CRM updated.")
                continue
            
            # ── BEHAVIORAL FOLLOW-UP INTELLIGENCE ──
            # Check if there is a pre-scheduled follow-up
            try:
                conn = get_db_connection()
                pending_draft = conn.execute(
                    "SELECT id FROM outreach_email_drafts WHERE recipient_email = ? AND status = 'scheduled' ORDER BY scheduled_at ASC LIMIT 1",
                    (prospect_email,)
                ).fetchone()
                conn.close()
                if pending_draft:
                    logger.info(f"⏭️ Pre-staged follow-up {dict(pending_draft)['id']} exists. Skipping dynamic generation.")
                    
                    # Schedule next wake check in 4 days (to check for reply again before the Day 7 follow-up)
                    import datetime as dt_module
                    wake_time = (dt_module.datetime.utcnow() + dt_module.timedelta(days=4)).isoformat()
                    Mem0.update_relationship_state(
                        user_id=user_id,
                        prospect_email=prospect_email,
                        state="Follow-up scheduled. Awaiting reply.",
                        next_action="Check Reply",
                        wake_at=wake_time
                    )
                    continue
            except Exception as e:
                logger.warning(f"Error checking pending drafts: {e}")

            # Check click data on the last sent draft for this prospect
            click_count = 0
            last_draft_id = None
            try:
                conn = get_db_connection()
                draft_row = conn.execute(
                    """SELECT id, clicks, subject FROM outreach_email_drafts 
                       WHERE user_id = ? AND recipient_email = ? AND status = 'sent'
                       ORDER BY sent_at DESC LIMIT 1""",
                    (user_id, prospect_email)
                ).fetchone()
                conn.close()
                
                if draft_row:
                    click_count = dict(draft_row).get("clicks", 0) or 0
                    last_draft_id = dict(draft_row)["id"]
            except Exception as e:
                logger.warning(f"Could not check click data for {prospect_email}: {e}")
            
            # Determine follow-up strategy based on behavioral signals
            if click_count > 0:
                # HIGH INTENT: They clicked but didn't reply → send a shorter, more direct follow-up
                campaign_goal = (
                    f"This prospect clicked your previous email {click_count} time(s) but hasn't replied. "
                    f"They're interested but hesitant. Write a SHORT follow-up (2-3 sentences max) "
                    f"that directly addresses what they might be thinking. Be direct about the ask."
                )
                logger.info(f"🔥 HIGH-INTENT follow-up for {prospect_email} ({click_count} clicks)")
                
                # Update CRM to reflect high intent
                Mem0.update_relationship_state(
                    user_id=user_id,
                    prospect_email=prospect_email,
                    state=f"High intent: {click_count} clicks, no reply yet",
                    intent_level="high" if hasattr(Mem0.update_relationship_state, '__code__') else None,
                    kanban_stage="Contacted"
                )
                
                Mem0.log_episodic_event(
                    user_id, prospect_email,
                    f"Behavioral Signal: {click_count} clicks, no reply",
                    {"draft_id": last_draft_id, "clicks": click_count}
                )
            else:
                # LOW ENGAGEMENT: No clicks, no reply → rewrite with different subject line
                campaign_goal = (
                    f"Previous email got zero engagement. Rewrite with a COMPLETELY DIFFERENT subject line "
                    f"and angle. Try a question-based subject line or a personalized insight. "
                    f"Goal: {action}. Be concise and change the approach entirely."
                )
                logger.info(f"📝 Subject rewrite follow-up for {prospect_email} (0 clicks)")
            
            # 3. Launch follow-up pipeline
            facts = json.loads(prospect.get("extracted_facts") or "{}")
            company_name = prospect.get("company_name", "Unknown")
            person_name = prospect.get("person_name", "Unknown")
            
            try:
                from app.agents.outreach_graph_v2 import run_outreach_pipeline_v2
                result = await run_outreach_pipeline_v2(
                    user_id=user_id,
                    company_name=company_name,
                    person_name=person_name,
                    role="",
                    campaign_goal=campaign_goal,
                    tone="professional",
                    additional_context=f"This is an automated follow-up. Previous clicks: {click_count}.",
                    episodic_memory="",
                    recipient_email=prospect_email
                )
                
                # Link follow-up draft to parent
                if last_draft_id and result.get("email_draft"):
                    try:
                        from app.services.email_outreach_service import ApprovalQueue
                        queue_result = ApprovalQueue.add_draft(
                            user_id=user_id,
                            draft_data=result,
                        )
                        new_draft_id = queue_result.get("draft_id")
                        if new_draft_id:
                            conn = get_db_connection()
                            conn.execute(
                                """UPDATE outreach_email_drafts 
                                   SET parent_draft_id = ?, followup_number = followup_number + 1,
                                       explanation = ?
                                   WHERE id = ?""",
                                (
                                    last_draft_id,
                                    f"Auto follow-up: {'High-intent (clicked)' if click_count > 0 else 'Subject rewrite (no engagement)'}",
                                    new_draft_id,
                                )
                            )
                            conn.commit()
                            conn.close()
                    except Exception as link_err:
                        logger.warning(f"Failed to link follow-up draft: {link_err}")
                
                # Schedule next wake (7 days for follow-up 2, then stop)
                import datetime as dt_module
                wake_time = (dt_module.datetime.utcnow() + dt_module.timedelta(days=7)).isoformat()
                Mem0.update_relationship_state(
                    user_id=user_id,
                    prospect_email=prospect_email,
                    state=f"Follow-up sent. Awaiting reply.",
                    next_action="Final Follow-Up",
                    wake_at=wake_time
                )
                
                logger.info(f"✅ Successfully drafted {action} for {prospect_email} in the background")
            except Exception as pipe_err:
                logger.error(f"Failed to generate follow up for {prospect_email}: {pipe_err}")

    except Exception as e:
        logger.error(f"Wake Job scheduler error: {e}")


def start_scheduler():
    """Start the background scheduler with persistent job store."""
    global scheduler
    
    if scheduler is not None:
        logger.info("Scheduler already running")
        return scheduler
    
    # Use SQLite job store for durable execution — jobs survive server restarts
    from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
    jobstores = {
        'default': SQLAlchemyJobStore(url=f'sqlite:///{DB_PATH.replace("founderos.db", "scheduler_jobs.db")}')
    }
    
    scheduler = AsyncIOScheduler(jobstores=jobstores)
    
    # Run every 60 seconds — check for due social media posts
    scheduler.add_job(
        check_and_publish,
        IntervalTrigger(seconds=60),
        id="auto_publisher",
        name="Auto-publish scheduled posts",
        replace_existing=True
    )
    
    # Run every 60 seconds — check for due scheduled email sends
    scheduler.add_job(
        check_and_send_scheduled_emails,
        IntervalTrigger(seconds=60),
        id="email_scheduler",
        name="Send scheduled outreach emails",
        replace_existing=True
    )
    
    # Run every 60 seconds — Wake Jobs (Long-Horizon Follow Ups)
    scheduler.add_job(
        check_and_process_wake_jobs,
        IntervalTrigger(seconds=60),
        id="wake_jobs_scheduler",
        name="Process Durable Wake Jobs",
        replace_existing=True
    )
    
    # Run every 6 hours — Proactive Intelligence Engine (Daily Briefs)
    scheduler.add_job(
        _run_proactive_briefs,
        IntervalTrigger(hours=6),
        id="proactive_engine",
        name="Generate Proactive Founder Briefs",
        replace_existing=True
    )
    
    # Run every 24 hours — Cache Cleanup (remove expired search results)
    scheduler.add_job(
        _run_cache_cleanup,
        IntervalTrigger(hours=24),
        id="cache_cleanup",
        name="Cleanup Expired Search Cache",
        replace_existing=True
    )
    
    scheduler.start()
    logger.info("🚀 Scheduler started (posts + emails + wake jobs + proactive engine + cache, persistent job store)")
    
    return scheduler


def stop_scheduler():
    """Stop the background scheduler."""
    global scheduler
    
    if scheduler:
        scheduler.shutdown()
        scheduler = None
        logger.info("Scheduler stopped")


# Helper function to schedule a new post
def schedule_post(
    user_id: str,
    content: str,
    platforms: list[str],
    scheduled_time: datetime,
    image_url: Optional[str] = None
) -> str:
    """Add a new post to the scheduling queue."""
    import uuid
    
    post_id = str(uuid.uuid4())
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        INSERT INTO scheduled_posts 
        (id, user_id, content, image_url, platforms, scheduled_time, status)
        VALUES (?, ?, ?, ?, ?, ?, 'pending')
    """, (
        post_id,
        user_id,
        content,
        image_url,
        json.dumps(platforms),
        scheduled_time.isoformat()
    ))
    
    conn.commit()
    conn.close()
    
    logger.info(f"📅 Scheduled post {post_id} for {scheduled_time}")
    
    return post_id


def get_scheduled_posts(user_id: str, status: Optional[str] = None) -> list[dict]:
    """Get all scheduled posts for a user."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if status:
        cursor.execute("""
            SELECT * FROM scheduled_posts 
            WHERE user_id = ? AND status = ?
            ORDER BY scheduled_time ASC
        """, (user_id, status))
    else:
        cursor.execute("""
            SELECT * FROM scheduled_posts 
            WHERE user_id = ?
            ORDER BY scheduled_time DESC
        """, (user_id,))
    
    posts = cursor.fetchall()
    conn.close()
    
    return [dict(post) for post in posts]


def cancel_scheduled_post(post_id: str, user_id: str) -> bool:
    """Cancel a pending scheduled post."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        UPDATE scheduled_posts 
        SET status = 'cancelled'
        WHERE id = ? AND user_id = ? AND status = 'pending'
    """, (post_id, user_id))
    
    affected = cursor.rowcount
    conn.commit()
    conn.close()
    
    return affected > 0


# =============================================================================
# PROACTIVE INTELLIGENCE ENGINE JOB
# =============================================================================

async def _run_proactive_briefs():
    """Generate proactive briefs for all active users."""
    try:
        from app.services.proactive_engine import ProactiveEngine
        conn = get_db_connection()
        # Get all users who have been active in the last 7 days
        rows = conn.execute(
            """SELECT DISTINCT user_id FROM jarvis_conversations 
               WHERE updated_at > datetime('now', '-7 days')
               LIMIT 50"""
        ).fetchall()
        conn.close()

        if not rows:
            return

        logger.info(f"🧠 Proactive Engine: Generating briefs for {len(rows)} active users")
        for row in rows:
            user_id = row["user_id"]
            try:
                brief = await ProactiveEngine.generate_daily_brief(user_id)
                sig_count = brief.get("signal_count", 0)
                if sig_count > 0:
                    logger.info(f"  📋 {user_id[:8]}... → {sig_count} signals")
            except Exception as user_err:
                logger.warning(f"  ⚠️ Brief failed for {user_id[:8]}...: {user_err}")

    except Exception as e:
        logger.error(f"Proactive Engine error: {e}")


async def _run_cache_cleanup():
    """Remove expired entries from the search cache."""
    try:
        from app.services.search_cache import cache_cleanup, cache_stats
        deleted = cache_cleanup()
        stats = cache_stats()
        logger.info(
            f"🧹 Cache cleanup done. Removed {deleted} expired entries. "
            f"Active: {stats.get('total_entries', 0)} | "
            f"Estimated savings: {stats.get('estimated_savings', '$0.00')}"
        )
    except Exception as e:
        logger.error(f"Cache cleanup error: {e}")

