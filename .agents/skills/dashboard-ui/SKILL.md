---
name: dashboard-ui
description: >
  Load when building or modifying any frontend UI — the dashboard home, agent cards,
  pipeline board, morning brief display, metrics cards, the Jarvis chat interface,
  stage selector, pending actions UI, or any React component in the FounderOS-AI frontend.
---

# Dashboard UI Skill

## Design principles (THE WOW principle applied to UI)

Every screen must answer: "Is Jarvis working for the founder, or is the founder doing work?"
- Jarvis's work is VISIBLE on screen without scrolling
- The founder's required input is MINIMAL (one click ideally)
- Progress feels REAL (pipeline cards moving is better than a number incrementing)
- The UI gets SMARTER over time (stage-aware, memory-aware)

## Current dashboard issues to fix

WRONG: "Active Tasks: 4 · Agents Running: 3" — founder doesn't care about process
RIGHT: "3 leads replied · 9 posts published · 18h saved · On track for 2 meetings"

WRONG: "Task me with finding leads, scraping a codebase, or researching..."
RIGHT: "What's your #1 goal this week?" — Jarvis interprets and activates agents

## Dashboard home layout (3-section structure)

```
┌─────────────────────────────────────────────────────┐
│  SECTION 1: Morning brief (Jarvis's work overnight) │
│  ├── Signal 1: [HOT] Nick opened email 4x → CTA    │
│  ├── Signal 2: [FUNDING] Sierra raised $350M → CTA  │
│  └── Signal 3: [STALE] 3 leads silent 7 days → CTA │
├─────────────────────────────────────────────────────┤
│  SECTION 2: Outcome metrics (results, not process)  │
│  ├── [Leads found: 47] [Emails sent: 12] [MRR: —]  │
│  └── [Goal progress: 2/5 meetings ⚠️ 3 needed]     │
├─────────────────────────────────────────────────────┤
│  SECTION 3: Active agents (stage-gated)             │
│  ├── Sales agent [ACTIVE] → pipeline mini-view      │
│  ├── Marketing agent [ACTIVE] → next post scheduled │
│  ├── Investor agent [LOCKED — unlocks at $1K MRR]  │
│  └── Ops agent [LOCKED — connect Stripe to unlock] │
└─────────────────────────────────────────────────────┤
│  Jarvis chat input: "What's your #1 goal today?"   │
└─────────────────────────────────────────────────────┘
```

## Stage-gated agents (frontend logic)

```typescript
const STAGE_GATES: Record<string, Record<string, string | null>> = {
  idea:        { lead_gen: null, marketing: null, investor: "Start fundraising to unlock", ops: "Connect Stripe to unlock" },
  pre_revenue: { lead_gen: null, marketing: null, community: null, investor: "Hit $1K MRR to unlock", ops: "Connect Stripe to unlock" },
  revenue:     { lead_gen: null, marketing: null, community: null, ops: null, analytics: null, investor: "Start a fundraise to unlock", talent: "Add 2+ team members to unlock" },
  fundraising: { lead_gen: null, investor: null, marketing: null, analytics: null, ops: "Connect Stripe to unlock" },
}

// null = active, string = locked message shown in greyed-out card
```

## Pipeline board (the dopamine loop)

Kanban board with 6 stages:
  Found → Contacted → Opened → Replied → Meeting → Closed

Leads move automatically via ATXP events — no manual dragging needed.
When a card moves, play a subtle slide animation.
This is what founders open the app every morning to see.

```typescript
interface PipelineLead {
  id: string
  name: string
  company: string
  stage: "found" | "contacted" | "opened" | "replied" | "meeting" | "closed"
  email_confidence: "verified_api" | "mx_confirmed" | "pattern_only" | "not_found"
  quality_score: number
  last_activity: Date
  hot_signal?: string  // "Opened 4x" | "Funding news" | etc.
}
```

Display email_confidence as a badge:
  verified_api   → green "Verified"
  mx_confirmed   → amber "Likely"
  pattern_only   → grey "Unverified"
  not_found      → grey "LinkedIn only"

## Morning brief card component

```typescript
interface MorningBriefItem {
  signal_type: "email_opened" | "funding_news" | "stale_pipeline" | "pain_point_post"
  priority: 100 | 70 | 40
  headline: string
  subtext: string
  cta_label: string
  cta_prompt: string   // fires into Jarvis on click
}
```

Priority badge colors:
  100 (Critical) → amber/warning
  70  (High)     → blue/info
  40  (Medium)   → grey/secondary

CTA button calls: `sendToJarvis(item.cta_prompt)` — pre-fills the chat and fires it.

## Agent cards (active vs locked)

Active card:
  - Agent name + green "Active" badge
  - 2 key metrics for that agent (stage-appropriate)
  - "Open" button → navigates to agent detail view

Locked card:
  - Agent name + grey "Locked" badge
  - Unlock condition shown as single line
  - Reduced opacity (0.6)
  - No click handler — hover shows unlock tooltip

## Outcome metrics (replace Active Tasks / Agents Running)

```typescript
const STAGE_METRICS: Record<string, MetricCard[]> = {
  pre_revenue: [
    { label: "leads found",    value: leadsFound,    delta: leadsFoundDelta },
    { label: "emails sent",    value: emailsSent,    suffix: `${openRate}% open` },
    { label: "posts live",     value: postsLive,     delta: impressionsDelta },
    { label: "goal progress",  value: `${meetingsDone}/${meetingsGoal}`, warn: meetingsDone < meetingsGoal * 0.5 },
  ],
  // ... etc per stage
}
```

Green delta when trending up. Amber warning when goal off-track.
