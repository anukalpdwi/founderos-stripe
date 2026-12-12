---
name: proactive-engine
description: >
  Load when working on the morning brief, proactive signals, daily summaries,
  follow-up reminders, pipeline staleness detection, weekly performance reports,
  or any feature where Jarvis surfaces intelligence WITHOUT being asked.
---

# Proactive Engine Skill

## File: backend/app/services/proactive_engine.py

## The Scan → Rank → Compose cycle

```
Scan:    Query DB for signals (stale pipeline, follow-ups due, funding news)
Rank:    Weight signals by priority (Critical=100, High=70, Medium=40)
Compose: Build morning brief with top 3 signals + one-click action buttons
Deliver: Surface on dashboard WITHOUT founder asking (proactive, not reactive)
```

## Exact SQL scans (from Technical Bible)

```python
# Stale pipeline — leads approved but not followed up
STALE_PIPELINE_SQL = """
    SELECT name, email, company_name, updated_at
    FROM outreach_drafts
    WHERE status = 'approved'
    AND updated_at < NOW() - INTERVAL '7 days'
    ORDER BY updated_at ASC
    LIMIT 10
"""

# Follow-ups due (semantic memory wake times)
FOLLOWUP_DUE_SQL = """
    SELECT *
    FROM outreach_semantic_memory
    WHERE wake_scheduled_at <= NOW()
    AND status = 'pending'
    ORDER BY wake_scheduled_at ASC
    LIMIT 10
"""

# High-intent leads (hiring signals or funding in extracted_facts)
HIGH_INTENT_SQL = """
    SELECT ef.*, p.name, p.company_name
    FROM extracted_facts ef
    JOIN prospects p ON ef.prospect_id = p.id
    WHERE ef.facts->>'hiring_signals' IS NOT NULL
       OR ef.facts->>'funding' IS NOT NULL
    AND ef.created_at > NOW() - INTERVAL '48 hours'
    ORDER BY ef.intent_score DESC
    LIMIT 5
"""
```

## Signal priority weights

```python
SIGNAL_WEIGHTS = {
    "email_opened_multiple_times": 100,   # Critical — reach out TODAY
    "prospect_raised_funding":      100,  # Critical — 72-hour window
    "prospect_posted_pain_point":    70,  # High — perfect timing
    "stale_pipeline_7_days":         70,  # High — pipeline at risk
    "followup_due":                  70,  # High — scheduled follow-up
    "linkedin_profile_viewed":       40,  # Medium — awareness signal
    "competitor_mentioned_by_lead":  40,  # Medium — switching intent
}
```

## Morning brief structure (what gets shown on dashboard)

```python
@dataclass
class MorningBriefItem:
    signal_type: str         # "email_opened" | "funding_news" | "stale_pipeline"
    priority: int            # 100 | 70 | 40
    headline: str            # "Nick Tippmann opened your email 4 times — no reply"
    subtext: str             # "High intent signal. Best follow-up window: today."
    cta_label: str           # "Follow up"
    cta_prompt: str          # Jarvis prompt to execute on click

@dataclass
class MorningBrief:
    user_id: str
    generated_at: datetime
    items: list[MorningBriefItem]   # top 3, sorted by priority desc
    pipeline_summary: PipelineSummary
    goal_progress: GoalProgress
```

## CTA prompt templates (for one-click actions)

```python
CTA_PROMPTS = {
    "email_opened": lambda name, count: (
        f"Write a short follow-up email to {name} who opened my email "
        f"{count} times but has not replied. Keep it under 3 sentences."
    ),
    "funding_news": lambda name, company, amount: (
        f"Write cold outreach to {name} at {company} congratulating them "
        f"on their {amount} raise and introducing FounderOS-AI for their GTM scaling."
    ),
    "stale_pipeline": lambda name: (
        f"Write a gentle re-engagement message to {name} who I haven't "
        f"heard from in 7+ days."
    ),
    "pain_point_post": lambda name, post_snippet: (
        f"Write a reply to {name}'s post about '{post_snippet}' that is helpful "
        f"and naturally introduces what FounderOS-AI does."
    ),
}
```

## Weekly brief (Sunday evening, auto-generated)

Metrics to include:
  - Total leads found this week vs last week (delta + %)
  - Emails sent, open rate, reply rate
  - Posts published + total impressions
  - Goal progress (e.g. "2/5 investor meetings booked")
  - Edit distance trend ("Your emails are getting shorter — reply rate up 12%")
  - One proactive recommendation based on patterns

## Frontend integration

The brief is surfaced as a card on the dashboard home — not a popup, not a modal.
It appears BEFORE the chat input. The founder sees their priorities before they type anything.

Each item has a clickable button that fires the CTA prompt into Jarvis automatically.
The founder reviews → clicks "Follow up" → Jarvis drafts → founder approves → ATXP executes.
