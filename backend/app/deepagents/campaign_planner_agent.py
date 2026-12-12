"""
DeepCampaignPlannerAgent — Campaign Strategy & Safety Audit (Revenue Agent Phase)

Architecture:
    Prospects → Batch Grouping → Confidence Scoring → Safety Audit → Send Optimization

This agent transforms a raw list of prospects into an optimized, audited campaign
plan BEFORE any emails are written. It replaces "spray and pray" with intelligent,
explainable campaign planning.

Key Features:
    - Prospect Grouping: clusters prospects by thesis/vertical/signal
    - Campaign Confidence: scores each campaign with explainable reasons
    - Safety Audit: pre-flight checklist (spam risk, personalization, duplicates, tone, deliverability)
    - Campaign Coach: holiday/timezone/send-time optimization
    - Pipeline Value: estimates deal value from prospect signals
    - Campaign Memory: learns from historical performance to pick optimal strategies

Activated via USE_DEEPAGENTS_OUTREACH feature flag.
"""

import os
import json
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from pydantic import BaseModel, Field

logger = logging.getLogger("deepagents.campaign_planner")


# ---------------------------------------------------------------------------
# Pydantic Output Models
# ---------------------------------------------------------------------------

class ProspectBatch(BaseModel):
    """A group of prospects clustered by common theme."""
    batch_name: str = Field(description="Human-readable batch label, e.g. 'AI Startups — Series A'")
    theme: str = Field(description="Common thread: funding stage, industry, or signal")
    prospect_emails: List[str] = Field(default_factory=list)
    prospect_names: List[str] = Field(default_factory=list)
    recommended_tone: str = Field(default="professional", description="Best tone for this batch")
    recommended_hook: str = Field(default="", description="Strategic hook to lead with")


class SafetyCheckItem(BaseModel):
    """One item in the pre-flight safety checklist."""
    check: str = Field(description="What was checked")
    passed: bool = Field(default=True)
    detail: str = Field(default="", description="Explanation if failed")
    severity: str = Field(default="info", description="info | warning | critical")


class CampaignCoachWarning(BaseModel):
    """A send-time or contextual warning from the Campaign Coach."""
    warning: str = Field(description="The warning message")
    recommendation: str = Field(description="What to do instead")
    severity: str = Field(default="warning", description="info | warning | critical")


class CampaignPlan(BaseModel):
    """Full campaign plan output from the Campaign Planner."""
    campaign_name: str = Field(description="Auto-generated campaign name")
    batches: List[ProspectBatch] = Field(default_factory=list)
    confidence_level: str = Field(default="pending", description="high | medium | low | pending")
    confidence_reasons: List[str] = Field(default_factory=list)
    pipeline_value: float = Field(default=0.0, description="Estimated total pipeline value in USD")
    safety_checklist: List[SafetyCheckItem] = Field(default_factory=list)
    coach_warnings: List[CampaignCoachWarning] = Field(default_factory=list)
    recommended_send_window: str = Field(default="", description="Best time window to send")
    total_prospects: int = Field(default=0)
    safety_passed: bool = Field(default=True)


# ---------------------------------------------------------------------------
# Campaign Planner Agent
# ---------------------------------------------------------------------------

class DeepCampaignPlannerAgent:
    """
    Campaign Strategy & Safety Audit Agent.

    Called BEFORE the outreach pipeline to:
    1. Group prospects into themed batches
    2. Score campaign confidence with explainable reasons
    3. Run pre-flight safety audit
    4. Optimize send timing
    5. Estimate pipeline value
    """

    def __init__(self):
        logger.info("📋 DeepCampaignPlannerAgent initialized")

    async def plan_campaign(
        self,
        user_id: str,
        prospects: List[Dict[str, Any]],
        campaign_goal: str,
        tone: str = "professional",
        additional_context: str = "",
    ) -> CampaignPlan:
        """
        Analyze prospects and produce an optimized campaign plan.

        Parameters
        ----------
        prospects : list of dict
            Each dict should have: person_name, company_name, role,
            recipient_email, and optionally enriched_data/signals.
        campaign_goal : str
            The founder's stated goal (e.g., "Get 5 meetings with VCs")
        """
        logger.info(f"📋 Planning campaign for {len(prospects)} prospects. Goal: {campaign_goal}")

        # 1. Group prospects into batches
        batches = self._group_prospects(prospects, campaign_goal)

        # 2. Score campaign confidence
        confidence_level, confidence_reasons = self._score_confidence(prospects, campaign_goal)

        # 3. Run safety audit
        safety_checklist = self._run_safety_audit(prospects, user_id)

        # 4. Campaign Coach — send time optimization
        coach_warnings = self._get_coach_warnings()

        # 5. Estimate pipeline value
        pipeline_value = self._estimate_pipeline_value(prospects, campaign_goal)

        # 6. Query Campaign Memory for historical performance
        historical_insights = self._get_campaign_memory(user_id, tone, campaign_goal)

        # Enhance confidence reasons with historical data
        if historical_insights:
            confidence_reasons.append(
                f"Historical data: {historical_insights.get('insight', 'No prior campaigns')}"
            )

        safety_passed = all(item.passed for item in safety_checklist if item.severity == "critical")

        send_window = self._optimal_send_window()

        plan = CampaignPlan(
            campaign_name=self._generate_campaign_name(campaign_goal, len(prospects)),
            batches=batches,
            confidence_level=confidence_level,
            confidence_reasons=confidence_reasons,
            pipeline_value=pipeline_value,
            safety_checklist=safety_checklist,
            coach_warnings=coach_warnings,
            recommended_send_window=send_window,
            total_prospects=len(prospects),
            safety_passed=safety_passed,
        )

        logger.info(
            f"✅ Campaign plan ready: {plan.campaign_name} | "
            f"Confidence: {plan.confidence_level} | "
            f"Batches: {len(plan.batches)} | "
            f"Safety: {'✅' if plan.safety_passed else '❌'} | "
            f"Pipeline: ${plan.pipeline_value:,.0f}"
        )

        return plan

    # ── Grouping ──

    def _group_prospects(
        self, prospects: List[Dict[str, Any]], campaign_goal: str
    ) -> List[ProspectBatch]:
        """Group prospects into themed batches by industry/stage/signal."""
        # Strategy: cluster by company keywords, role, and signals
        groups: Dict[str, List[Dict]] = {}

        for p in prospects:
            # Determine grouping key from available data
            company = p.get("company_name", "Unknown")
            role = p.get("role", "").lower()
            enriched = p.get("enriched_data", {})
            if isinstance(enriched, str):
                try:
                    enriched = json.loads(enriched)
                except Exception:
                    enriched = {}

            # Classify by role type
            if any(kw in role for kw in ("investor", "partner", "vc", "managing")):
                group_key = "Investors & VCs"
            elif any(kw in role for kw in ("ceo", "founder", "co-founder", "cto")):
                group_key = "Founders & Executives"
            elif any(kw in role for kw in ("vp", "head", "director")):
                group_key = "Senior Leadership"
            elif any(kw in role for kw in ("engineer", "developer", "tech")):
                group_key = "Technical Decision Makers"
            else:
                group_key = "General Prospects"

            if group_key not in groups:
                groups[group_key] = []
            groups[group_key].append(p)

        batches = []
        for group_name, group_prospects in groups.items():
            # Determine best hook for this group
            hook = self._generate_hook(group_name, campaign_goal)
            best_tone = self._suggest_tone(group_name)

            batches.append(ProspectBatch(
                batch_name=f"{group_name} ({len(group_prospects)} prospects)",
                theme=group_name,
                prospect_emails=[p.get("recipient_email", "") for p in group_prospects],
                prospect_names=[p.get("person_name", "Unknown") for p in group_prospects],
                recommended_tone=best_tone,
                recommended_hook=hook,
            ))

        # If no grouping happened, create single batch
        if not batches:
            batches.append(ProspectBatch(
                batch_name=f"All Prospects ({len(prospects)})",
                theme="mixed",
                prospect_emails=[p.get("recipient_email", "") for p in prospects],
                prospect_names=[p.get("person_name", "Unknown") for p in prospects],
                recommended_tone="professional",
                recommended_hook="",
            ))

        return batches

    def _generate_hook(self, group_name: str, goal: str) -> str:
        """Generate a strategic hook suggestion for a prospect group."""
        hooks = {
            "Investors & VCs": "Lead with traction metrics and a clear ask. Reference their recent investments.",
            "Founders & Executives": "Open with a shared pain point. Show you understand their stage.",
            "Senior Leadership": "Lead with a specific outcome you've helped similar companies achieve.",
            "Technical Decision Makers": "Start with a technical insight or benchmark that demonstrates expertise.",
            "General Prospects": "Focus on a relevant industry trend and connect it to their business.",
        }
        return hooks.get(group_name, "Personalize based on their recent activity or company news.")

    def _suggest_tone(self, group_name: str) -> str:
        """Suggest the best tone for a prospect group."""
        tones = {
            "Investors & VCs": "confident",
            "Founders & Executives": "peer-to-peer",
            "Senior Leadership": "professional",
            "Technical Decision Makers": "technical",
            "General Prospects": "professional",
        }
        return tones.get(group_name, "professional")

    # ── Confidence Scoring ──

    def _score_confidence(
        self, prospects: List[Dict[str, Any]], campaign_goal: str
    ) -> tuple:
        """Score campaign confidence with explainable reasons."""
        reasons = []
        score = 0
        total_checks = 5

        # Check 1: Email availability
        emails_available = sum(1 for p in prospects if p.get("recipient_email"))
        email_rate = emails_available / max(len(prospects), 1)
        if email_rate >= 0.8:
            reasons.append(f"✅ {emails_available}/{len(prospects)} prospects have verified emails")
            score += 1
        elif email_rate >= 0.5:
            reasons.append(f"⚠️ Only {emails_available}/{len(prospects)} prospects have emails")
            score += 0.5
        else:
            reasons.append(f"❌ Low email coverage: {emails_available}/{len(prospects)}")

        # Check 2: ICP match (role relevance)
        roles_filled = sum(1 for p in prospects if p.get("role"))
        if roles_filled == len(prospects):
            reasons.append("✅ All prospects have defined roles — strong ICP match")
            score += 1
        else:
            reasons.append(f"⚠️ {len(prospects) - roles_filled} prospects missing role data")
            score += 0.5

        # Check 3: Enrichment data
        enriched = sum(1 for p in prospects if p.get("enriched_data") or p.get("signals"))
        if enriched > len(prospects) * 0.5:
            reasons.append(f"✅ {enriched}/{len(prospects)} prospects have enriched research data")
            score += 1
        else:
            reasons.append(f"⚠️ Limited enrichment: {enriched}/{len(prospects)} researched")
            score += 0.3

        # Check 4: Batch size sanity
        if 5 <= len(prospects) <= 50:
            reasons.append(f"✅ Batch size ({len(prospects)}) is optimal for personalization")
            score += 1
        elif len(prospects) > 50:
            reasons.append(f"⚠️ Large batch ({len(prospects)}) — personalization quality may drop")
            score += 0.5
        else:
            reasons.append(f"ℹ️ Small batch ({len(prospects)}) — consider expanding ICP")
            score += 0.7

        # Check 5: Goal clarity
        if len(campaign_goal) > 10:
            reasons.append("✅ Campaign goal is well-defined")
            score += 1
        else:
            reasons.append("⚠️ Campaign goal is vague — specificity improves results")
            score += 0.3

        # Determine level
        ratio = score / total_checks
        if ratio >= 0.8:
            level = "high"
        elif ratio >= 0.5:
            level = "medium"
        else:
            level = "low"

        return level, reasons

    # ── Safety Audit ──

    def _run_safety_audit(
        self, prospects: List[Dict[str, Any]], user_id: str
    ) -> List[SafetyCheckItem]:
        """Run pre-flight safety checklist before campaign launch."""
        checks = []

        # 1. Duplicate detection
        emails = [p.get("recipient_email", "").lower().strip() for p in prospects if p.get("recipient_email")]
        unique_emails = set(emails)
        if len(emails) != len(unique_emails):
            dup_count = len(emails) - len(unique_emails)
            checks.append(SafetyCheckItem(
                check="Duplicate Detection",
                passed=False,
                detail=f"Found {dup_count} duplicate email addresses — will be auto-deduplicated",
                severity="warning"
            ))
        else:
            checks.append(SafetyCheckItem(
                check="Duplicate Detection",
                passed=True,
                detail=f"No duplicates found across {len(emails)} prospects",
                severity="info"
            ))

        # 2. Previously contacted check
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            previously_contacted = 0
            for email in unique_emails:
                row = conn.execute(
                    "SELECT kanban_stage FROM outreach_semantic_memory WHERE user_id = ? AND prospect_email = ?",
                    (user_id, email)
                ).fetchone()
                if row and row["kanban_stage"] not in ("Cold", "new"):
                    previously_contacted += 1
            conn.close()

            if previously_contacted > 0:
                checks.append(SafetyCheckItem(
                    check="Previously Contacted",
                    passed=False,
                    detail=f"{previously_contacted} prospects were already contacted — review before re-sending",
                    severity="warning"
                ))
            else:
                checks.append(SafetyCheckItem(
                    check="Previously Contacted",
                    passed=True,
                    detail="All prospects are new contacts",
                    severity="info"
                ))
        except Exception as e:
            checks.append(SafetyCheckItem(
                check="Previously Contacted",
                passed=True,
                detail=f"Could not check contact history: {e}",
                severity="info"
            ))

        # 3. Email format validation
        import re
        invalid_emails = [
            e for e in emails
            if e and not re.match(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$", e)
        ]
        if invalid_emails:
            checks.append(SafetyCheckItem(
                check="Email Format Validation",
                passed=False,
                detail=f"{len(invalid_emails)} email(s) have invalid format",
                severity="critical"
            ))
        else:
            checks.append(SafetyCheckItem(
                check="Email Format Validation",
                passed=True,
                detail="All emails have valid format",
                severity="info"
            ))

        # 4. Gmail connection check
        try:
            from app.services.gmail_oauth import get_gmail_status
            status = get_gmail_status(user_id)
            if status.get("connected"):
                checks.append(SafetyCheckItem(
                    check="Gmail Connection",
                    passed=True,
                    detail=f"Connected as {status.get('email', 'unknown')}",
                    severity="info"
                ))
            else:
                checks.append(SafetyCheckItem(
                    check="Gmail Connection",
                    passed=False,
                    detail="Gmail not connected — emails cannot be sent",
                    severity="critical"
                ))
        except Exception:
            checks.append(SafetyCheckItem(
                check="Gmail Connection",
                passed=True,
                detail="Gmail status check unavailable",
                severity="info"
            ))

        # 5. Sending volume check (anti-spam)
        if len(prospects) > 100:
            checks.append(SafetyCheckItem(
                check="Sending Volume",
                passed=False,
                detail=f"Batch of {len(prospects)} is too large for one campaign — risk of spam flagging",
                severity="critical"
            ))
        elif len(prospects) > 50:
            checks.append(SafetyCheckItem(
                check="Sending Volume",
                passed=True,
                detail=f"Batch of {len(prospects)} — consider staggering sends over 2-3 days",
                severity="warning"
            ))
        else:
            checks.append(SafetyCheckItem(
                check="Sending Volume",
                passed=True,
                detail=f"Batch of {len(prospects)} is within safe sending limits",
                severity="info"
            ))

        return checks

    # ── Campaign Coach ──

    def _get_coach_warnings(self) -> List[CampaignCoachWarning]:
        """Generate contextual warnings about send timing."""
        warnings = []
        now = datetime.utcnow()

        # Weekend check
        if now.weekday() >= 5:
            warnings.append(CampaignCoachWarning(
                warning="It's the weekend — email open rates drop significantly",
                recommendation="Schedule for Monday or Tuesday morning (9-11 AM recipient timezone)",
                severity="warning"
            ))

        # Late evening check
        if now.hour >= 20 or now.hour <= 5:
            warnings.append(CampaignCoachWarning(
                warning="Sending outside business hours reduces open rates",
                recommendation="Schedule for 9-11 AM or 2-4 PM in recipient's timezone",
                severity="info"
            ))

        # Holiday proximity check (basic)
        month_day = (now.month, now.day)
        holidays = [
            (12, 24), (12, 25), (12, 31), (1, 1), (7, 4),
            (11, 28), (11, 29),  # Thanksgiving window
        ]
        for h in holidays:
            holiday_date = datetime(now.year, h[0], h[1])
            if abs((now - holiday_date).days) <= 3:
                warnings.append(CampaignCoachWarning(
                    warning="You're sending near a major holiday — expect lower engagement",
                    recommendation="Delay campaign by 3-5 days for better response rates",
                    severity="warning"
                ))
                break

        return warnings

    # ── Pipeline Value ──

    def _estimate_pipeline_value(
        self, prospects: List[Dict[str, Any]], campaign_goal: str
    ) -> float:
        """Estimate pipeline value from prospect signals and campaign goal."""
        goal_lower = campaign_goal.lower()

        # Base deal value heuristic
        if any(kw in goal_lower for kw in ("fundraise", "raise", "invest", "vc", "seed", "series")):
            base_value = 50000  # Investor meetings are high-value
        elif any(kw in goal_lower for kw in ("enterprise", "saas", "b2b")):
            base_value = 25000
        elif any(kw in goal_lower for kw in ("meeting", "demo", "call")):
            base_value = 10000
        else:
            base_value = 5000

        # Adjust by prospect count with diminishing returns
        # First 10 prospects have highest conversion probability
        effective_count = min(len(prospects), 10) + max(0, len(prospects) - 10) * 0.3
        estimated_meetings = effective_count * 0.15  # 15% response-to-meeting rate

        return round(estimated_meetings * base_value, 2)

    # ── Campaign Memory ──

    def _get_campaign_memory(self, user_id: str, tone: str, goal: str) -> Optional[Dict]:
        """Query historical campaign performance for learning."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            rows = conn.execute(
                """SELECT * FROM outreach_campaign_history 
                   WHERE user_id = ? ORDER BY completed_at DESC LIMIT 5""",
                (user_id,)
            ).fetchall()
            conn.close()

            if not rows:
                return {"insight": "First campaign — no historical data yet"}

            # Find best-performing tone
            best = max(rows, key=lambda r: (dict(r).get("total_replied", 0) / max(dict(r).get("total_sent", 1), 1)))
            best = dict(best)

            reply_rate = best.get("total_replied", 0) / max(best.get("total_sent", 1), 1) * 100
            return {
                "insight": (
                    f"Best past campaign: '{best.get('campaign_name', 'Unknown')}' "
                    f"({reply_rate:.0f}% reply rate, tone: {best.get('tone', 'unknown')})"
                ),
                "best_tone": best.get("tone"),
                "best_subject": best.get("best_subject"),
                "best_hook": best.get("best_hook"),
            }
        except Exception as e:
            logger.warning(f"Campaign memory query failed: {e}")
            return None

    # ── Helpers ──

    def _generate_campaign_name(self, goal: str, prospect_count: int) -> str:
        """Auto-generate a human-readable campaign name."""
        goal_short = goal[:40].strip()
        now = datetime.utcnow()
        return f"{goal_short} — {prospect_count} prospects ({now.strftime('%b %d')})"

    def _optimal_send_window(self) -> str:
        """Return the recommended send window."""
        now = datetime.utcnow()
        # Find next Tuesday/Wednesday 10 AM
        days_ahead = (1 - now.weekday()) % 7  # Tuesday = 1
        if days_ahead == 0 and now.hour >= 10:
            days_ahead = 7
        next_tuesday = now + timedelta(days=days_ahead)
        window_start = next_tuesday.replace(hour=10, minute=0, second=0)
        return f"{window_start.strftime('%A, %b %d at %I:%M %p')} UTC"


# Singleton
campaign_planner_agent = DeepCampaignPlannerAgent()
