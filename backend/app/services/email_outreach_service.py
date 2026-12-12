"""
Email Outreach Service — Prospect & Campaign Management + HITL Approval Queue

Handles:
- Prospect CRUD (SQLite)
- Campaign lifecycle (create → generate → review → approve)
- HITL Approval Queue (drafts wait for human approval)
- Episodic Memory (learns from approvals/rejections for long-term improvement)
"""

import uuid
import json
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime

logger = logging.getLogger("email_outreach_service")


# ============================================================================
# DATABASE TABLE INITIALIZATION
# ============================================================================

def _ensure_tables():
    """Create outreach tables if they don't exist."""
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_prospects (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                company TEXT NOT NULL,
                role TEXT NOT NULL,
                linkedin_url TEXT,
                notes TEXT,
                enriched_data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Deduplication Index: Prevents same user adding same LinkedIn profile twice
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_prospect_dedup 
            ON outreach_prospects (user_id, linkedin_url)
        """)
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_campaigns (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                goal TEXT NOT NULL,
                tone TEXT DEFAULT 'professional',
                target_audience TEXT,
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_email_drafts (
                id TEXT PRIMARY KEY,
                campaign_id TEXT,
                prospect_id TEXT,
                user_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                cta TEXT,
                tone TEXT,
                personalization_hooks TEXT,
                prospect_research TEXT,
                critic_score REAL,
                critic_verdict TEXT,
                critic_feedback TEXT,
                reflexion_count INTEGER DEFAULT 0,
                trace_id TEXT,
                status TEXT DEFAULT 'pending_review',
                human_edits TEXT,
                recipient_email TEXT,
                sent_at TIMESTAMP,
                scheduled_at TIMESTAMP,
                gmail_message_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Encrypted Gmail OAuth tokens per user
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_gmail_tokens (
                user_id TEXT PRIMARY KEY,
                access_token TEXT NOT NULL,
                refresh_token TEXT NOT NULL,
                token_expiry TEXT,
                gmail_address TEXT,
                connected_at TEXT
            )
        """)
        
        # Draft Versions (Snapshots)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_draft_versions (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                subject TEXT,
                body TEXT,
                author TEXT,
                change_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (draft_id) REFERENCES outreach_email_drafts(id)
            )
        """)

        # Add new columns to existing drafts table (safe — ignores if exists)
        for col in ['recipient_email TEXT', 'sent_at TIMESTAMP', 'scheduled_at TIMESTAMP', 'gmail_message_id TEXT', 
                    'trust_classification TEXT', 'evidence_sources TEXT', 'review_metrics TEXT']:
            try:
                conn.execute(f"ALTER TABLE outreach_email_drafts ADD COLUMN {col}")
            except Exception:
                pass  # Column already exists
        
        # Episodic memory for outreach lessons learned
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_lessons (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                lesson_type TEXT NOT NULL,
                lesson_text TEXT NOT NULL,
                source_draft_id TEXT,
                confidence REAL DEFAULT 0.5,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Phase 3 - Mem0: Episodic Events (Chronological History)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_episodic_events (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                prospect_email TEXT NOT NULL,
                action TEXT NOT NULL,
                context_data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Phase 3 - Mem0: Semantic Memory (Persisted Prospect Facts)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_semantic_memory (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                prospect_email TEXT NOT NULL,
                company_name TEXT,
                person_name TEXT,
                extracted_facts TEXT,
                relationship_state TEXT DEFAULT 'new',
                next_action TEXT,
                wake_scheduled_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, prospect_email)
            )
        """)
        
        # Add new columns to existing memory table (safe — ignores if exists)
        for col in ['intent_level TEXT DEFAULT "unknown"', 'kanban_stage TEXT DEFAULT "Cold"']:
            try:
                conn.execute(f"ALTER TABLE outreach_semantic_memory ADD COLUMN {col}")
            except Exception:
                pass  # Column already exists
        
        # ── Revenue Agent Schema Additions ──
        # New columns on campaigns: confidence, pipeline value, batch count
        for col in [
            'confidence_level TEXT DEFAULT "pending"',
            'confidence_reasons TEXT',       # JSON array of reason strings
            'pipeline_value REAL DEFAULT 0',
            'total_batches INTEGER DEFAULT 0',
            'sent_count INTEGER DEFAULT 0',
            'replied_count INTEGER DEFAULT 0',
            'clicked_count INTEGER DEFAULT 0',
        ]:
            try:
                conn.execute(f"ALTER TABLE outreach_campaigns ADD COLUMN {col}")
            except Exception:
                pass
        
        # New columns on drafts: click tracking, explanation, parent linkage
        for col in [
            'clicks INTEGER DEFAULT 0',
            'last_interaction_at TIMESTAMP',
            'explanation TEXT',          # AI-generated "why this email" summary
            'parent_draft_id TEXT',      # links follow-up to original
            'followup_number INTEGER DEFAULT 0',
        ]:
            try:
                conn.execute(f"ALTER TABLE outreach_email_drafts ADD COLUMN {col}")
            except Exception:
                pass
        
        # Campaign History — stores completed campaign metrics for Campaign Memory
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_campaign_history (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                campaign_name TEXT,
                tone TEXT,
                goal TEXT,
                total_sent INTEGER DEFAULT 0,
                total_replied INTEGER DEFAULT 0,
                total_clicks INTEGER DEFAULT 0,
                avg_critic_score REAL,
                best_subject TEXT,
                best_hook TEXT,
                completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"Could not create outreach tables: {e}")


# Initialize tables on import
_ensure_tables()


# ============================================================================
# PROSPECT MANAGER
# ============================================================================

class ProspectManager:
    """CRUD operations for sales prospects."""
    
    @staticmethod
    def add_prospect(
        user_id: str,
        name: str,
        company: str,
        role: str,
        linkedin_url: str = "",
        notes: str = ""
    ) -> dict:
        """Add a new prospect."""
        try:
            from app.db.database import get_db_connection
            prospect_id = str(uuid.uuid4())
            conn = get_db_connection()
            conn.execute(
                """INSERT OR IGNORE INTO outreach_prospects (id, user_id, name, company, role, linkedin_url, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (prospect_id, user_id, name, company, role, linkedin_url, notes)
            )
            conn.commit()
            conn.close()
            return {"id": prospect_id, "name": name, "company": company, "role": role,
                    "linkedin_url": linkedin_url, "notes": notes}
        except Exception as e:
            logger.error(f"Failed to add prospect: {e}")
            return {"error": str(e)}
    
    @staticmethod
    def get_prospects(user_id: str) -> List[dict]:
        """Get all prospects for a user."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                "SELECT * FROM outreach_prospects WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to get prospects: {e}")
            return []
    
    @staticmethod
    def get_prospect(prospect_id: str) -> Optional[dict]:
        """Get a single prospect by ID."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            row = conn.execute(
                "SELECT * FROM outreach_prospects WHERE id = ?", (prospect_id,)
            ).fetchone()
            conn.close()
            return dict(row) if row else None
        except Exception as e:
            logger.error(f"Failed to get prospect: {e}")
            return None
    
    @staticmethod
    def update_prospect_enrichment(prospect_id: str, enriched_data: dict):
        """Update prospect with enriched research data."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                "UPDATE outreach_prospects SET enriched_data = ?, updated_at = ? WHERE id = ?",
                (json.dumps(enriched_data), datetime.utcnow().isoformat(), prospect_id)
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to update prospect enrichment: {e}")
    
    @staticmethod
    def delete_prospect(prospect_id: str) -> bool:
        """Delete a prospect."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute("DELETE FROM outreach_prospects WHERE id = ?", (prospect_id,))
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to delete prospect: {e}")
            return False


# ============================================================================
# CAMPAIGN MANAGER
# ============================================================================

class CampaignManager:
    """Campaign lifecycle management."""
    
    @staticmethod
    def create_campaign(
        user_id: str,
        name: str,
        goal: str,
        tone: str = "professional",
        target_audience: str = ""
    ) -> dict:
        """Create a new campaign."""
        try:
            from app.db.database import get_db_connection
            campaign_id = str(uuid.uuid4())
            conn = get_db_connection()
            conn.execute(
                """INSERT INTO outreach_campaigns (id, user_id, name, goal, tone, target_audience)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (campaign_id, user_id, name, goal, tone, target_audience)
            )
            conn.commit()
            conn.close()
            return {"id": campaign_id, "name": name, "goal": goal, "tone": tone, "status": "active"}
        except Exception as e:
            logger.error(f"Failed to create campaign: {e}")
            return {"error": str(e)}
    
    @staticmethod
    def get_campaigns(user_id: str) -> List[dict]:
        """Get all campaigns with draft counts."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                """SELECT c.*, 
                       (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id) as total_drafts,
                       (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id AND status = 'approved') as approved_drafts,
                       (SELECT COUNT(*) FROM outreach_email_drafts WHERE campaign_id = c.id AND status = 'pending_review') as pending_drafts
                   FROM outreach_campaigns c WHERE c.user_id = ? ORDER BY c.created_at DESC""",
                (user_id,)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to get campaigns: {e}")
            return []


# ============================================================================
# APPROVAL QUEUE — HITL (Human-in-the-Loop)
# ============================================================================

class ApprovalQueue:
    """Manages drafts awaiting human approval."""
    
    @staticmethod
    def add_draft(
        user_id: str,
        draft_data: dict,
        campaign_id: str = None,
        prospect_id: str = None
    ) -> dict:
        """Add a draft to the approval queue."""
        try:
            from app.db.database import get_db_connection
            draft_id = str(uuid.uuid4())
            conn = get_db_connection()
            conn.execute(
                """INSERT INTO outreach_email_drafts 
                   (id, campaign_id, prospect_id, user_id, subject, body, cta, tone,
                    personalization_hooks, prospect_research, critic_score, critic_verdict,
                    critic_feedback, reflexion_count, trace_id, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    draft_id, campaign_id, prospect_id, user_id,
                    draft_data.get("email_draft", {}).get("subject", ""),
                    draft_data.get("email_draft", {}).get("body", ""),
                    draft_data.get("email_draft", {}).get("cta", ""),
                    draft_data.get("email_draft", {}).get("tone", "professional"),
                    json.dumps(draft_data.get("email_draft", {}).get("personalization_hooks", [])),
                    json.dumps(draft_data.get("prospect_research", {})),
                    draft_data.get("critique", {}).get("hallucination_score", 0),
                    draft_data.get("critique", {}).get("verdict", "unknown"),
                    draft_data.get("critique", {}).get("feedback", ""),
                    draft_data.get("reflexion_count", 0),
                    draft_data.get("trace_id", ""),
                    "pending_review"
                )
            )
            conn.commit()
            conn.close()
            return {"draft_id": draft_id, "status": "pending_review"}
        except Exception as e:
            logger.error(f"Failed to add draft to queue: {e}")
            return {"error": str(e)}
    
    @staticmethod
    def get_pending_drafts(user_id: str) -> List[dict]:
        """Get all drafts awaiting approval."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                """SELECT * FROM outreach_email_drafts 
                   WHERE user_id = ? AND status = 'pending_review'
                   ORDER BY created_at DESC""",
                (user_id,)
            ).fetchall()
            conn.close()
            results = []
            for r in rows:
                d = dict(r)
                d["personalization_hooks"] = json.loads(d.get("personalization_hooks", "[]"))
                d["prospect_research"] = json.loads(d.get("prospect_research", "{}"))
                results.append(d)
            return results
        except Exception as e:
            logger.error(f"Failed to get pending drafts: {e}")
            return []
    
    @staticmethod
    def get_all_drafts(user_id: str) -> List[dict]:
        """Get all drafts for a user (all statuses)."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                """SELECT * FROM outreach_email_drafts 
                   WHERE user_id = ? ORDER BY created_at DESC""",
                (user_id,)
            ).fetchall()
            conn.close()
            results = []
            for r in rows:
                d = dict(r)
                d["personalization_hooks"] = json.loads(d.get("personalization_hooks", "[]"))
                d["prospect_research"] = json.loads(d.get("prospect_research", "{}"))
                results.append(d)
            return results
        except Exception as e:
            logger.error(f"Failed to get drafts: {e}")
            return []
    
    @staticmethod
    def approve_draft(draft_id: str) -> bool:
        """Approve a draft."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                "UPDATE outreach_email_drafts SET status = 'approved', updated_at = ? WHERE id = ?",
                (datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to approve draft: {e}")
            return False
    
    @staticmethod
    def reject_draft(draft_id: str, feedback: str = "") -> bool:
        """Reject a draft with optional feedback."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                "UPDATE outreach_email_drafts SET status = 'rejected', critic_feedback = ?, updated_at = ? WHERE id = ?",
                (feedback, datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to reject draft: {e}")
            return False
    
    @staticmethod
    def edit_draft(draft_id: str, subject: str, body: str) -> bool:
        """Save human edits to a draft (Review Engine patch validation)."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            
            # 1. Fetch current version to snapshot it
            old_draft = conn.execute("SELECT subject, body FROM outreach_email_drafts WHERE id = ?", (draft_id,)).fetchone()
            if old_draft:
                version_id = str(uuid.uuid4())
                # In a full system we'd auto-increment version, for MVP we just snapshot it
                conn.execute(
                    """INSERT INTO outreach_draft_versions 
                       (id, draft_id, version, subject, body, author, change_reason)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (version_id, draft_id, 1, old_draft["subject"], old_draft["body"], "AI", "Pre-edit snapshot")
                )
            
            # 2. Update the draft with the human edits
            conn.execute(
                """UPDATE outreach_email_drafts 
                   SET subject = ?, body = ?, human_edits = 'true', status = 'approved', updated_at = ? 
                   WHERE id = ?""",
                (subject, body, datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to edit draft (Review Engine): {e}")
            return False
    
    @staticmethod
    def mark_sent(draft_id: str, message_id: str, recipient_email: str) -> bool:
        """Mark a draft as sent after deterministic delivery."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                """UPDATE outreach_email_drafts 
                   SET status = 'sent', gmail_message_id = ?, recipient_email = ?,
                       sent_at = ?, updated_at = ?
                   WHERE id = ?""",
                (message_id, recipient_email,
                 datetime.utcnow().isoformat(), datetime.utcnow().isoformat(), draft_id)
            )
            
            # --- PHASE 5: CRM SYNC ---
            # Pivot the prospect in the internal CRM to 'Contacted' stage
            # We fetch user_id from the draft first
            row = conn.execute("SELECT user_id FROM outreach_email_drafts WHERE id = ?", (draft_id,)).fetchone()
            if row:
                user_id = row["user_id"]
                conn.execute(
                    """UPDATE outreach_semantic_memory 
                       SET kanban_stage = 'Contacted', updated_at = ?
                       WHERE user_id = ? AND prospect_email = ?""",
                    (datetime.utcnow().isoformat(), user_id, recipient_email)
                )
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to mark draft as sent: {e}")
            return False

    @staticmethod
    def mark_failed(draft_id: str, error_msg: str) -> bool:
        """Mark a draft as failed after attempting delivery."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                """UPDATE outreach_email_drafts 
                   SET status = 'failed', critic_feedback = ?, updated_at = ?
                   WHERE id = ?""",
                (f"SEND FAILURE: {error_msg}", datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to mark draft as failed: {e}")
            return False
    
    @staticmethod
    def update_recipient_email(draft_id: str, recipient_email: str) -> bool:
        """Update recipient email on a draft."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                "UPDATE outreach_email_drafts SET recipient_email = ?, updated_at = ? WHERE id = ?",
                (recipient_email, datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to update recipient: {e}")
            return False
    
    @staticmethod
    def schedule_send(draft_id: str, scheduled_at: str) -> bool:
        """Schedule a draft for future delivery."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                """UPDATE outreach_email_drafts 
                   SET status = 'scheduled', scheduled_at = ?, updated_at = ?
                   WHERE id = ?""",
                (scheduled_at, datetime.utcnow().isoformat(), draft_id)
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"Failed to schedule draft: {e}")
            return False
    
    @staticmethod
    def get_draft_by_id(draft_id: str) -> Optional[dict]:
        """Get a single draft by ID."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            row = conn.execute(
                "SELECT * FROM outreach_email_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            conn.close()
            if row:
                d = dict(row)
                d["personalization_hooks"] = json.loads(d.get("personalization_hooks", "[]"))
                d["prospect_research"] = json.loads(d.get("prospect_research", "{}"))
                return d
            return None
        except Exception as e:
            logger.error(f"Failed to get draft: {e}")
            return None
    
    @staticmethod
    def get_scheduled_due() -> list:
        """Get all scheduled drafts that are due for sending."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            now = datetime.utcnow().isoformat()
            rows = conn.execute(
                """SELECT * FROM outreach_email_drafts 
                   WHERE status = 'scheduled' AND scheduled_at <= ?
                   ORDER BY scheduled_at ASC""",
                (now,)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to get scheduled drafts: {e}")
            return []


# ============================================================================
# EPISODIC MEMORY — Long-term learning from HITL feedback
# ============================================================================

class EpisodicMemory:
    """
    Stores lessons learned from human approvals/rejections.
    These lessons are injected into the Writer Agent's prompt for future campaigns,
    creating a continuously improving system.
    """
    
    @staticmethod
    def learn_from_approval(user_id: str, draft_id: str, was_edited: bool = False):
        """
        When a human approves a draft, extract what worked.
        If they edited it first, learn from the delta.
        """
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            draft = conn.execute(
                "SELECT * FROM outreach_email_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            
            if draft:
                draft = dict(draft)
                lesson_type = "approval_with_edit" if was_edited else "approval"
                lesson_text = f"Tone '{draft.get('tone', 'professional')}' worked well. "
                
                if was_edited:
                    lesson_text += "The human edited the draft before approving — the original writing needed adjustment."
                else:
                    lesson_text += "Draft was approved without edits — the writing style was ideal."
                
                hooks = json.loads(draft.get("personalization_hooks", "[]"))
                if hooks:
                    lesson_text += f" Effective personalization hooks: {', '.join(hooks[:3])}."
                
                lesson_id = str(uuid.uuid4())
                conn.execute(
                    """INSERT INTO outreach_lessons (id, user_id, lesson_type, lesson_text, source_draft_id, confidence)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (lesson_id, user_id, lesson_type, lesson_text, draft_id, 0.7 if not was_edited else 0.5)
                )
                conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to learn from approval: {e}")
    
    @staticmethod
    def learn_from_rejection(user_id: str, draft_id: str, feedback: str):
        """When a human rejects a draft, store what to avoid."""
        try:
            from app.db.database import get_db_connection
            lesson_id = str(uuid.uuid4())
            lesson_text = f"AVOID: {feedback}" if feedback else "Draft was rejected — quality was insufficient."
            conn = get_db_connection()
            conn.execute(
                """INSERT INTO outreach_lessons (id, user_id, lesson_type, lesson_text, source_draft_id, confidence)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (lesson_id, user_id, "rejection", lesson_text, draft_id, 0.8)
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to learn from rejection: {e}")
    
    @staticmethod
    def get_lessons(user_id: str, limit: int = 10) -> str:
        """
        Retrieve recent lessons for injection into Writer Agent prompt.
        Returns formatted string for the episodic memory slot.
        """
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                """SELECT lesson_type, lesson_text, confidence 
                   FROM outreach_lessons WHERE user_id = ? 
                   ORDER BY confidence DESC, created_at DESC LIMIT ?""",
                (user_id, limit)
            ).fetchall()
            conn.close()
            
            if not rows:
                return "No previous lessons available."
            
            lessons = []
            for r in rows:
                r = dict(r)
                lessons.append(f"- [{r['lesson_type'].upper()}] {r['lesson_text']}")
            
            return "\n".join(lessons)
        except Exception as e:
            logger.error(f"Failed to get lessons: {e}")
            return "No previous lessons available."
    
    @staticmethod
    def log_sent_event(
        user_id: str, draft_id: str, recipient_email: str,
        subject: str, campaign_goal: str = ""
    ):
        """
        Log a sent email to episodic memory.
        Enables future follow-up intelligence: "What did I last send to Patrick?"
        """
        try:
            from app.db.database import get_db_connection
            lesson_id = str(uuid.uuid4())
            lesson_text = (
                f"SENT email to {recipient_email}. "
                f"Subject: '{subject}'. "
                f"Goal: {campaign_goal or 'outreach'}. "
                f"Timestamp: {datetime.utcnow().isoformat()}. "
                f"Draft ID: {draft_id}."
            )
            conn = get_db_connection()
            conn.execute(
                """INSERT INTO outreach_lessons 
                   (id, user_id, lesson_type, lesson_text, source_draft_id, confidence)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (lesson_id, user_id, "sent", lesson_text, draft_id, 0.9)
            )
            conn.commit()
            conn.close()
            logger.info(f"Episodic memory: logged sent event for draft {draft_id}")
        except Exception as e:
            logger.error(f"Failed to log sent event: {e}")

# ============================================================================
# MEM0 ARCHITECTURE — Episodic & Semantic Memory for Long-Horizon Reasoning
# ============================================================================

class Mem0:
    """Stateful memory for dynamic multi-step outreach."""
    
    @staticmethod
    def log_episodic_event(user_id: str, prospect_email: str, action: str, context_data: dict = None):
        """Log a timeline event (e.g., 'sent_initial', 'received_reply', 'scheduled_bump')."""
        if not prospect_email:
            return
        try:
            from app.db.database import get_db_connection
            event_id = str(uuid.uuid4())
            context_str = json.dumps(context_data or {})
            conn = get_db_connection()
            conn.execute(
                """INSERT INTO outreach_episodic_events (id, user_id, prospect_email, action, context_data)
                   VALUES (?, ?, ?, ?, ?)""",
                (event_id, user_id, prospect_email, action, context_str)
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to log episodic event: {e}")

    @staticmethod
    def upsert_semantic_memory(user_id: str, prospect_email: str, company_name: str, person_name: str, extracted_facts: dict):
        """Store core facts about the prospect so the agent doesn't need to re-research them for follow-ups."""
        if not prospect_email:
            return
        try:
            from app.db.database import get_db_connection
            facts_str = json.dumps(extracted_facts)
            conn = get_db_connection()
            
            # Check if exists
            row = conn.execute(
                "SELECT id FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?",
                (user_id, prospect_email)
            ).fetchone()
            
            if row:
                conn.execute(
                    """UPDATE outreach_semantic_memory 
                       SET company_name = ?, person_name = ?, extracted_facts = ?, updated_at = ?
                       WHERE id = ?""",
                    (company_name, person_name, facts_str, datetime.utcnow().isoformat(), row["id"])
                )
            else:
                mem_id = str(uuid.uuid4())
                conn.execute(
                    """INSERT INTO outreach_semantic_memory 
                       (id, user_id, prospect_email, company_name, person_name, extracted_facts)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (mem_id, user_id, prospect_email, company_name, person_name, facts_str)
                )
            conn.commit()
        except Exception as e:
            logger.error(f"Failed to upsert semantic memory: {e}")

    @staticmethod
    def get_due_wake_jobs() -> list:
        """Fetch all semantic memories where wake_scheduled_at is in the past."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            now = datetime.utcnow().isoformat()
            rows = conn.execute(
                """SELECT * FROM outreach_semantic_memory 
                   WHERE wake_scheduled_at IS NOT NULL AND wake_scheduled_at < ?""",
                (now,)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to fetch wake jobs: {e}")
            return []

    @staticmethod
    def mark_failed(user_id: str, prospect_email: str):
        """Mark a prospect as failed/error state."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            conn.execute(
                """UPDATE outreach_semantic_memory 
                   SET kanban_stage = 'Failed', updated_at = ?
                   WHERE user_id = ? AND prospect_email = ?""",
                (datetime.utcnow().isoformat(), user_id, prospect_email)
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to mark prospect as failed: {e}")

    @staticmethod
    def update_relationship_state(user_id: str, prospect_email: str, state: str, next_action: str = None, wake_at: str = None, kanban_stage: str = None):
        """Update the compacted context state ("Intent: High", etc.), next scheduled action, and optional kanban stage."""
        if not prospect_email:
            return
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            row = conn.execute(
                "SELECT * FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?",
                (user_id, prospect_email)
            ).fetchone()
            
            now_iso = datetime.utcnow().isoformat()
            if row:
                if kanban_stage:
                    conn.execute(
                        """UPDATE outreach_semantic_memory 
                           SET relationship_state = ?, next_action = ?, wake_scheduled_at = ?, kanban_stage = ?, updated_at = ?
                           WHERE user_id = ? AND prospect_email = ?""",
                        (state, next_action, wake_at, kanban_stage, now_iso, user_id, prospect_email)
                    )
                else:
                    conn.execute(
                        """UPDATE outreach_semantic_memory 
                           SET relationship_state = ?, next_action = ?, wake_scheduled_at = ?, updated_at = ?
                           WHERE user_id = ? AND prospect_email = ?""",
                        (state, next_action, wake_at, now_iso, user_id, prospect_email)
                    )
            else:
                mem_id = str(uuid.uuid4())
                k_stage = kanban_stage or "Cold"
                conn.execute(
                    """INSERT INTO outreach_semantic_memory 
                       (id, user_id, prospect_email, relationship_state, next_action, wake_scheduled_at, kanban_stage, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (mem_id, user_id, prospect_email, state, next_action, wake_at, k_stage, now_iso)
                )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to update relationship state: {e}")
            
    @staticmethod
    def get_memory_context(user_id: str, prospect_email: str) -> dict:
        """Fetch both semantic facts and episodic history for the LLM."""
        if not prospect_email:
            return {"semantic": {}, "episodic_history": []}
            
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            
            # Semantic
            sem = conn.execute(
                "SELECT * FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?",
                (user_id, prospect_email)
            ).fetchone()
            
            # Episodic
            ep_rows = conn.execute(
                """SELECT action, context_data, created_at 
                   FROM outreach_episodic_events 
                   WHERE user_id = ? AND prospect_email = ? 
                   ORDER BY created_at ASC""",
                (user_id, prospect_email)
            ).fetchall()
            
            conn.close()
            
            semantic_data = dict(sem) if sem else {}
            if "extracted_facts" in semantic_data and semantic_data["extracted_facts"]:
                semantic_data["extracted_facts"] = json.loads(semantic_data["extracted_facts"])
                
            history = []
            for r in ep_rows:
                d = dict(r)
                if d["context_data"]:
                    d["context_data"] = json.loads(d["context_data"])
                history.append(d)
                
            return {
                "semantic": semantic_data,
                "episodic_history": history
            }
        except Exception as e:
            logger.error(f"Failed to get memory context: {e}")
            return {"semantic": {}, "episodic_history": []}


# ============================================================================
# CRM & FOUNDER FEED SERVICE
# ============================================================================

class CRMService:
    @staticmethod
    def get_crm_board(user_id: str) -> dict:
        """Fetch all prospects for a user, partitioned by kanban_stage."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                "SELECT * FROM outreach_semantic_memory WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,)
            ).fetchall()
            conn.close()
            
            board = {"Cold": [], "Contacted": [], "Replied": [], "Meeting Booked": []}
            for r in rows:
                stage = r["kanban_stage"]
                if stage not in board:
                    board[stage] = []
                data = dict(r)
                if data.get("extracted_facts"):
                    data["extracted_facts"] = json.loads(data["extracted_facts"])
                board[stage].append(data)
                
            return board
        except Exception as e:
            logger.error(f"Failed to fetch CRM board: {e}")
            return {"Cold": [], "Contacted": [], "Replied": [], "Meeting Booked": []}

    @staticmethod
    def get_founder_feed(user_id: str) -> list:
        """Fetch recent high-intent episodic events (like replies) or intent changes."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            # Fetch events where action indicates a reply or high-intent change
            rows = conn.execute(
                """SELECT e.id, e.prospect_email, e.action, e.context_data, e.created_at, 
                          s.company_name, s.person_name, s.intent_level
                   FROM outreach_episodic_events e
                   LEFT JOIN outreach_semantic_memory s ON e.prospect_email = s.prospect_email AND e.user_id = s.user_id
                   WHERE e.user_id = ? AND e.action LIKE '%Reply%'
                   ORDER BY e.created_at DESC LIMIT 20""",
                (user_id,)
            ).fetchall()
            conn.close()
            
            feed = []
            for r in rows:
                data = dict(r)
                if data.get("context_data"):
                    data["context_data"] = json.loads(data["context_data"])
                feed.append(data)
            return feed
        except Exception as e:
            logger.error(f"Failed to fetch Founder Feed: {e}")
            return []


# Initialize tables when module is imported
_ensure_tables()
