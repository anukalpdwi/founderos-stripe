---
name: marketing-agent
description: >
  Load when building the Marketing Agent — LinkedIn content engine, Twitter/X threads,
  newsletter drafts, SEO content, social media scheduling via ATXP, content calendar,
  post performance tracking, or brand voice learning via edit distance.
---

# Marketing Agent Skill

## Agent purpose

The Marketing Agent makes the founder's online presence run on autopilot.
Founder sets brand voice + weekly themes ONCE. Agent generates content, schedules
it at optimal times via ATXP approval flow, tracks performance, and learns
from every edit the founder makes (via the existing edit distance style model).

## Content generation pipeline

```
1. Read UCP  →  extract: ICP, tone, topics, platform preferences
2. Generate  →  30 days of posts for LinkedIn + X threads
3. Propose   →  ATXPLedger.propose(requires_approval=True) for each post
4. Schedule  →  optimal time slots (LinkedIn: Tue/Thu 7-9am, X: daily 8am/6pm)
5. Founder   →  reviews batch, edits any post, approves
6. Execute   →  ATXPLedger.execute() → post via platform API
7. Learn     →  calculate edit distance → update style memory
```

## Brand voice setup (stored in UCP COMPANY_DNA section)

```python
@dataclass
class BrandVoice:
    tone: str           # "professional" | "casual" | "technical" | "inspirational"
    topics: list[str]   # ["AI agents", "founder lessons", "GTM strategy"]
    avoid: list[str]    # ["buzzwords", "excessive emoji", "humblebrag"]
    cta_style: str      # "question" | "statement" | "soft"
    emoji_density: float  # learned from edit distance (0.0 = none, 1.0 = heavy)
    avg_post_length: int  # learned from edit distance (chars)
    hashtag_count: int    # learned from published posts
```

## LinkedIn post structure (what converts best for founders)

```
Hook line (first line — must stop the scroll)
  → Contrarian take / surprising stat / "I made a mistake" / "unpopular opinion"

Body (2-5 short paragraphs, 1-2 sentences each)
  → Story or insight, not feature-list
  → White space between every paragraph

CTA (last line)
  → Question that invites comments (algorithm boost)
  → Or: "Save this if you found it useful"

Hashtags (3-5 max, placed at bottom)
```

## ATXP integration for posts

```python
async def schedule_linkedin_post(user_id: str, content: str, scheduled_at: datetime):
    tx_id = await ATXPLedger.propose(
        user_id=user_id,
        action_type="linkedin_post",
        payload={
            "content": content,
            "platform": "linkedin",
            "scheduled_at": scheduled_at.isoformat(),
        },
        requires_approval=True,   # founder must approve before posting
        description=f"LinkedIn post scheduled for {scheduled_at.strftime('%a %b %d %I:%M%p')}",
    )
    return tx_id
```

## Post performance tracking

After each post is published:
```python
@dataclass
class PostPerformance:
    tx_id: str
    platform: str
    published_at: datetime
    impressions: int
    likes: int
    comments: int
    reposts: int
    profile_clicks: int
    edit_distance: float   # how much founder edited vs generated
    performance_score: float  # (likes + comments*3 + reposts*2) / impressions
```

Track: which topics perform best, what posting times convert, hook line patterns.
Feed insights back into the weekly brief ("Your 'unpopular opinion' hooks get 3x more comments").

## Community agent (complement to marketing)

When marketing is active, also monitor:
- Reddit r/SaaS, r/Entrepreneur, r/startups — mentions of your product or ICP pain points
- LinkedIn comments on industry posts from ICPs
- Twitter/X searches for ICP frustration keywords

Draft replies in founder's voice → ATXP approval queue → founder clicks approve → post.
Each reply is low-effort for the founder but builds brand presence compoundingly.
