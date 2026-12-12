"""
Proactive Intelligence Engine — The $1B Differentiator.

Instead of waiting for the founder to ask, this engine continuously scans
all connected data sources (email replies, CRM state, competitor news,
calendar) and generates a personalized "Daily Brief" + real-time alerts.

This is what makes founders addicted:
  "I didn't even ask, and it already knew."

Architecture:
  1. DataScanner    — Pulls signals from Gmail, CRM, LinkedIn, News
  2. SignalRanker   — Scores signals by urgency and relevance
  3. BriefComposer  — Uses Claude/Gemini to synthesize a human-quality brief
  4. AlertDispatcher— Pushes high-urgency items in real-time via WebSocket
"""

import os
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field, asdict

logger = logging.getLogger("proactive_engine")


# =============================================================================
# SIGNAL TYPES
# =============================================================================

class SignalType:
    """Categories of proactive signals the engine detects."""
    REPLY_RECEIVED = "reply_received"           # A prospect replied to outreach
    MEETING_TODAY = "meeting_today"              # Calendar event with a prospect
    COMPETITOR_NEWS = "competitor_news"          # Competitor made news
    PROSPECT_TRIGGER = "prospect_trigger"       # A tracked prospect raised funding, hired, etc.
    PIPELINE_STALE = "pipeline_stale"           # Deals with no activity in 5+ days
    CONTENT_DUE = "content_due"                 # Scheduled post coming up
    FOLLOW_UP_DUE = "follow_up_due"             # Follow-up email is overdue
    WEEKLY_SUMMARY = "weekly_summary"           # End-of-week performance recap
    HIGH_INTENT_LEAD = "high_intent_lead"       # A lead that scores very high


class SignalPriority:
    CRITICAL = "critical"   # Needs action NOW (e.g. hot lead replied)
    HIGH = "high"           # Action needed today
    MEDIUM = "medium"       # FYI, useful context
    LOW = "low"             # Background intel


@dataclass
class ProactiveSignal:
    """A single intelligence signal detected by the engine."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: str = ""
    priority: str = SignalPriority.MEDIUM
    title: str = ""
    summary: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    suggested_action: str = ""          # What should the founder do?
    auto_action_available: bool = False # Can Jarvis handle this autonomously?
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    acknowledged: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# =============================================================================
# DATA SCANNERS — Each scanner produces signals from a specific source
# =============================================================================

class CRMScanner:
    """Scan the outreach CRM for actionable signals."""

    @staticmethod
    def scan(user_id: str) -> List[ProactiveSignal]:
        signals = []
        try:
            from app.db.database import get_db_connection

            conn = get_db_connection()

            # 1. Stale Pipeline: Drafts approved but not sent in 3+ days
            three_days_ago = (datetime.utcnow() - timedelta(days=3)).isoformat()
            stale_rows = conn.execute(
                """SELECT id, recipient_email, subject
                   FROM outreach_email_drafts
                   WHERE user_id = ? AND status = 'approved' AND updated_at < ?
                   LIMIT 5""",
                (user_id, three_days_ago)
            ).fetchall()

            for row in stale_rows:
                r = dict(row)
                recipient = r.get('recipient_email', 'Unknown')
                signals.append(ProactiveSignal(
                    type=SignalType.PIPELINE_STALE,
                    priority=SignalPriority.HIGH,
                    title=f"Stale Deal: {recipient}",
                    summary=f"Your email to {recipient} "
                            f"(\"{r.get('subject', '')[:40]}...\") was approved but never sent.",
                    suggested_action="Send the email or archive the draft.",
                    auto_action_available=True,
                    data=r
                ))

            # 2. Follow-ups due: Wake jobs that are overdue
            now = datetime.utcnow().isoformat()
            overdue_rows = conn.execute(
                """SELECT prospect_email, person_name, company_name, next_action
                   FROM outreach_semantic_memory
                   WHERE user_id = ? AND wake_scheduled_at <= ? AND next_action IS NOT NULL
                   LIMIT 5""",
                (user_id, now)
            ).fetchall()

            for row in overdue_rows:
                r = dict(row)
                signals.append(ProactiveSignal(
                    type=SignalType.FOLLOW_UP_DUE,
                    priority=SignalPriority.HIGH,
                    title=f"Follow-up due: {r.get('person_name', r.get('prospect_email', 'Unknown'))}",
                    summary=f"Time to follow up with {r.get('person_name')} at {r.get('company_name')}. "
                            f"Suggested action: {r.get('next_action', 'Send bump email')}.",
                    suggested_action=r.get("next_action", "Send follow-up"),
                    auto_action_available=True,
                    data=r
                ))

            # 3. Recent Replies (Hot Leads)
            recent_replies = conn.execute(
                """SELECT prospect_email, person_name, company_name, relationship_state
                   FROM outreach_semantic_memory
                   WHERE user_id = ? AND relationship_state LIKE '%Replied%'
                   ORDER BY updated_at DESC LIMIT 5""",
                (user_id,)
            ).fetchall()

            for row in recent_replies:
                r = dict(row)
                signals.append(ProactiveSignal(
                    type=SignalType.REPLY_RECEIVED,
                    priority=SignalPriority.CRITICAL,
                    title=f"🔥 {r.get('person_name', 'Someone')} replied!",
                    summary=f"{r.get('person_name')} at {r.get('company_name')} replied to your outreach. "
                            f"Status: {r.get('relationship_state', 'Unknown')}.",
                    suggested_action="Review reply and respond within 24 hours.",
                    auto_action_available=False,
                    data=r
                ))

            conn.close()
        except Exception as e:
            logger.warning(f"CRM scan error (table may not exist yet): {e}")

        return signals


class ContentScanner:
    """Scan scheduled content for upcoming deadlines."""

    @staticmethod
    def scan(user_id: str) -> List[ProactiveSignal]:
        signals = []
        try:
            from app.db.database import get_db_connection

            conn = get_db_connection()
            tomorrow = (datetime.utcnow() + timedelta(hours=24)).isoformat()
            now = datetime.utcnow().isoformat()

            upcoming = conn.execute(
                """SELECT id, content, platforms, scheduled_time
                   FROM scheduled_posts
                   WHERE user_id = ? AND status = 'pending'
                   AND scheduled_time BETWEEN ? AND ?
                   ORDER BY scheduled_time ASC LIMIT 3""",
                (user_id, now, tomorrow)
            ).fetchall()
            conn.close()

            for row in upcoming:
                r = dict(row)
                signals.append(ProactiveSignal(
                    type=SignalType.CONTENT_DUE,
                    priority=SignalPriority.MEDIUM,
                    title=f"📝 Content going live soon",
                    summary=f"Your post to {r.get('platforms', '?')} is scheduled for "
                            f"{r.get('scheduled_time', 'soon')}. Preview: \"{str(r.get('content', ''))[:60]}...\"",
                    suggested_action="Review before it auto-publishes.",
                    data=r
                ))
        except Exception as e:
            logger.warning(f"Content scan error: {e}")

        return signals


class ProspectScanner:
    """Scan Mem0 prospect memory for high-intent signals."""

    @staticmethod
    def scan(user_id: str) -> List[ProactiveSignal]:
        signals = []
        try:
            from app.db.database import get_db_connection

            conn = get_db_connection()
            # Find prospects with strong hiring signals or recent funding
            rows = conn.execute(
                """SELECT prospect_email, person_name, company_name, extracted_facts
                   FROM outreach_semantic_memory
                   WHERE user_id = ? AND extracted_facts IS NOT NULL
                   ORDER BY updated_at DESC LIMIT 20""",
                (user_id,)
            ).fetchall()
            conn.close()

            for row in rows:
                r = dict(row)
                facts_str = r.get("extracted_facts", "{}")
                try:
                    facts = json.loads(facts_str) if isinstance(facts_str, str) else facts_str
                except:
                    facts = {}

                # Detect high-intent signals
                hiring = facts.get("hiring_signals", [])
                tech = facts.get("tech_stack", [])
                news = facts.get("recent_news", "")

                intent_score = 0
                reasons = []
                if hiring and len(hiring) > 0:
                    intent_score += 3
                    reasons.append(f"Hiring: {', '.join(hiring[:2])}")
                if "funding" in str(news).lower() or "raised" in str(news).lower():
                    intent_score += 5
                    reasons.append(f"Recent funding: {str(news)[:80]}")
                if tech and len(tech) >= 3:
                    intent_score += 1
                    reasons.append(f"Rich tech stack ({len(tech)} tools)")

                if intent_score >= 4:
                    signals.append(ProactiveSignal(
                        type=SignalType.HIGH_INTENT_LEAD,
                        priority=SignalPriority.HIGH,
                        title=f"🎯 High-Intent: {r.get('person_name', 'Unknown')} at {r.get('company_name', '?')}",
                        summary=f"This prospect scores {intent_score}/10 on intent. Reasons: {'; '.join(reasons)}",
                        suggested_action="Prioritize outreach to this prospect.",
                        data={**r, "intent_score": intent_score, "reasons": reasons}
                    ))
        except Exception as e:
            logger.warning(f"Prospect scan error: {e}")

        return signals


# =============================================================================
# SIGNAL RANKER — Sorts and deduplicates signals
# =============================================================================

PRIORITY_WEIGHTS = {
    SignalPriority.CRITICAL: 100,
    SignalPriority.HIGH: 70,
    SignalPriority.MEDIUM: 40,
    SignalPriority.LOW: 10,
}


def rank_signals(signals: List[ProactiveSignal]) -> List[ProactiveSignal]:
    """Sort signals by priority (highest first), then by creation time."""
    return sorted(
        signals,
        key=lambda s: (-PRIORITY_WEIGHTS.get(s.priority, 0), s.created_at),
    )


# =============================================================================
# BRIEF COMPOSER — Generates a human-quality Daily Brief
# =============================================================================

async def compose_daily_brief(user_id: str, signals: List[ProactiveSignal]) -> Dict[str, Any]:
    """
    Takes ranked signals and composes a concise, actionable Daily Brief.
    Uses AI to synthesize — no LLM call if <3 signals (just formats directly).
    """
    if not signals:
        return {
            "user_id": user_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "headline": "All clear! No urgent items today. 🧘",
            "signals": [],
            "action_items": [],
            "signal_count": 0
        }

    # Separate by priority
    critical = [s for s in signals if s.priority == SignalPriority.CRITICAL]
    high = [s for s in signals if s.priority == SignalPriority.HIGH]
    medium = [s for s in signals if s.priority == SignalPriority.MEDIUM]

    # Build action items
    action_items = []
    for s in signals:
        if s.suggested_action:
            action_items.append({
                "signal_id": s.id,
                "action": s.suggested_action,
                "priority": s.priority,
                "auto_available": s.auto_action_available,
                "context": s.title
            })

    # Generate headline
    if critical:
        headline = f"🔥 {len(critical)} urgent item{'s' if len(critical) > 1 else ''} need your attention!"
    elif high:
        headline = f"📋 {len(high)} important item{'s' if len(high) > 1 else ''} for today."
    else:
        headline = f"✅ {len(signals)} updates. Nothing urgent."

    brief = {
        "user_id": user_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "headline": headline,
        "signals": [s.to_dict() for s in signals[:10]],  # Cap at 10 for readability
        "action_items": action_items[:5],  # Top 5 actions
        "signal_count": len(signals),
        "breakdown": {
            "critical": len(critical),
            "high": len(high),
            "medium": len(medium),
            "low": len(signals) - len(critical) - len(high) - len(medium)
        }
    }

    logger.info(
        f"📋 Daily Brief generated for {user_id[:8]}... "
        f"({len(critical)} critical, {len(high)} high, {len(medium)} medium)"
    )

    return brief


# =============================================================================
# MAIN ENTRY POINT — Called by the scheduler
# =============================================================================

class ProactiveEngine:
    """The core engine that coordinates scanning, ranking, and composing intelligence."""

    @staticmethod
    async def generate_daily_brief(user_id: str) -> Dict[str, Any]:
        """
        Full pipeline: Scan → Rank → Compose.
        Called by the scheduler every morning or on-demand by Jarvis.
        """
        logger.info(f"🧠 Running Proactive Engine for user {user_id[:8]}...")

        # Run all scanners
        all_signals: List[ProactiveSignal] = []
        all_signals.extend(CRMScanner.scan(user_id))
        all_signals.extend(ContentScanner.scan(user_id))
        all_signals.extend(ProspectScanner.scan(user_id))

        # Rank
        ranked = rank_signals(all_signals)

        # Compose
        brief = await compose_daily_brief(user_id, ranked)

        # Persist the brief for retrieval via API
        ProactiveEngine._save_brief(user_id, brief)

        return brief

    @staticmethod
    def _save_brief(user_id: str, brief: Dict[str, Any]):
        """Persist the latest brief to SQLite for dashboard retrieval."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()

            conn.execute("""
                CREATE TABLE IF NOT EXISTS proactive_briefs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    brief_json TEXT NOT NULL,
                    generated_at TEXT,
                    acknowledged INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            brief_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO proactive_briefs (id, user_id, brief_json, generated_at) VALUES (?, ?, ?, ?)",
                (brief_id, user_id, json.dumps(brief), brief.get("generated_at"))
            )
            conn.commit()
            conn.close()
            logger.info(f"💾 Brief saved: {brief_id[:8]}")
        except Exception as e:
            logger.error(f"Failed to save brief: {e}")

    @staticmethod
    def get_latest_brief(user_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve the most recent brief for a user."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()

            conn.execute("""
                CREATE TABLE IF NOT EXISTS proactive_briefs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    brief_json TEXT NOT NULL,
                    generated_at TEXT,
                    acknowledged INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            row = conn.execute(
                "SELECT * FROM proactive_briefs WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
                (user_id,)
            ).fetchone()
            conn.close()

            if row:
                data = dict(row)
                data["brief"] = json.loads(data.get("brief_json", "{}"))
                return data
            return None
        except Exception as e:
            logger.error(f"Failed to get brief: {e}")
            return None


# =============================================================================
# FORMAT FOR JARVIS CHAT — When user asks "What's new?" or "Brief me"
# =============================================================================

def format_brief_for_chat(brief: Dict[str, Any]) -> str:
    """Format the Daily Brief as a beautiful Jarvis chat response."""
    if not brief:
        return "No briefing available yet. I'll generate one shortly."

    parts = []
    parts.append(f"## 🧠 Your Daily Brief")
    parts.append(f"*Generated: {brief.get('generated_at', 'now')}*\n")
    parts.append(f"**{brief.get('headline', '')}**\n")

    breakdown = brief.get("breakdown", {})
    if any(breakdown.values()):
        parts.append(
            f"📊 **Signal Breakdown**: "
            f"🔴 {breakdown.get('critical', 0)} Critical | "
            f"🟠 {breakdown.get('high', 0)} High | "
            f"🟡 {breakdown.get('medium', 0)} Medium | "
            f"🟢 {breakdown.get('low', 0)} Low\n"
        )

    # Top signals
    signals = brief.get("signals", [])
    if signals:
        parts.append("### 📋 Key Updates\n")
        for i, sig in enumerate(signals[:7], 1):
            priority_icon = {
                "critical": "🔴",
                "high": "🟠",
                "medium": "🟡",
                "low": "🟢"
            }.get(sig.get("priority", ""), "⚪")
            parts.append(f"{i}. {priority_icon} **{sig.get('title', '')}**")
            parts.append(f"   {sig.get('summary', '')}")
            if sig.get("suggested_action"):
                parts.append(f"   → *{sig['suggested_action']}*")
            parts.append("")

    # Action items
    actions = brief.get("action_items", [])
    if actions:
        parts.append("### ⚡ Recommended Actions\n")
        for a in actions[:5]:
            auto = " *(I can handle this automatically)*" if a.get("auto_available") else ""
            parts.append(f"- **{a.get('context', '')}**: {a.get('action', '')}{auto}")

    parts.append("\n---")
    parts.append("*Say \"handle it\" for any item and I'll take care of it.*")

    return "\n".join(parts)
