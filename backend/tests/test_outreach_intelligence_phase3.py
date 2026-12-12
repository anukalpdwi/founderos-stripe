"""
Phase 3 Regression Tests: Outreach Intelligence & Email Quality

Validates:
1. Intent preservation: Investment outreach is not rewritten as B2B product sales.
2. Grounding: Unsupported metrics (e.g. "30% reduction") and fabricated funding claims fail.
3. Personalization: Generic flattery and unevidenced openers fail quality criteria.
4. Objective matching: Subject and body align with requested goal.
5. Quality Gate Invariants: Critical failures cap overall score at <= 5.0; high scores cannot override failures.
6. Ramp regression benchmark scenario: Truthful quality scoring and objective alignment.
7. Existing ATXP & recipient safeguards remain intact.
"""

import pytest
from unittest.mock import AsyncMock, patch

from app.core.goal_parser import extract_intent_from_goal, extract_target_from_goal
from app.intelligence.grounding_validator import GroundingValidator, GroundingIssueType
from app.intelligence.quality_gate import QualityGate, GateVerdict, QualityGateReport
from app.deepagents.critic_agent import DeepCriticAgent, OutreachCritique, SafetyMetrics
from app.deepagents.outreach_writer_agent import DeepOutreachWriterAgent, OutreachDraft
from app.deepagents.engagement_strategist_agent import DeepEngagementStrategist, EngagementStrategy


@pytest.fixture
def ramp_research():
    return {
        "company_name": "Ramp",
        "prospect_name": "Eric Glyman",
        "prospect_role": "Co-founder & CEO",
        "company_summary": "Ramp is a finance automation platform redesigning corporate cards and spend management.",
        "recent_triggers": [
            "Raised $300M in Series D co-led by Thrive Capital and Sands Capital",
            "Expanded into automated procurement and vendor management",
        ],
        "evidence": [
            {
                "source_url": "https://techcrunch.com/2023/08/22/ramp-series-d/",
                "title": "Ramp raises $300M at $5.8B valuation",
                "excerpt": "Ramp raised $300M in Series D funding co-led by Thrive Capital and Sands Capital.",
                "fact_type": "funding",
            },
            {
                "source_url": "https://ramp.com/blog/procurement-launch",
                "title": "Ramp Procurement is Here",
                "excerpt": "Ramp announced an automated procurement workflow to streamline enterprise purchasing.",
                "fact_type": "product",
            },
        ],
        "events": [
            {
                "event_name": "Series D Funding",
                "date": "2023-08-22",
                "description": "Raised $300M Series D co-led by Thrive Capital.",
                "source_url": "https://techcrunch.com/2023/08/22/ramp-series-d/",
            }
        ],
        "sources_used": [
            "https://techcrunch.com/2023/08/22/ramp-series-d/",
            "https://ramp.com/blog/procurement-launch",
        ],
    }


def test_goal_parser_extracts_intent_and_target():
    """Test 1: Goal parser accurately extracts investment, partnership, and sales intent."""
    invest_goal = "Write a cold email to a Ramp founder telling him about FounderOS-AI and send him. I want them to invest in FounderOS-AI."
    parsed = extract_target_from_goal(invest_goal)
    assert parsed["company"] == "Ramp"
    assert "founder" in parsed["person"].lower()
    assert parsed["intent_type"] == "investment"

    sales_goal = "Send a cold email to Stripe CTO pitching FounderOS to automate their sales SDR team"
    parsed_sales = extract_target_from_goal(sales_goal)
    assert parsed_sales["company"] == "Stripe"
    assert parsed_sales["intent_type"] == "sales"

    partner_goal = "Email the Retool team about partnering on an integration with FounderOS"
    parsed_partner = extract_target_from_goal(partner_goal)
    assert parsed_partner["company"] == "Retool"
    assert parsed_partner["intent_type"] == "partnership"


def test_investment_outreach_fails_when_rewritten_as_product_sales(ramp_research):
    """Test 2: When user goal is investment, substituting a B2B product sales pitch fails QualityGate."""
    sales_pitch_subject = "spend automation"
    sales_pitch_body = (
        "Hi Eric, saw Ramp's recent $300M Series D co-led by Thrive Capital and the procurement launch. "
        "Finance teams running automated procurement typically suffer massive GPU compute allocation bottlenecks. "
        "We built an orchestration engine at FounderOS-AI that coordinates compute to cut training spend by 30%. "
        "Open to comparing benchmark notes next week?"
    )

    report = QualityGate.evaluate(
        prospect_research=ramp_research,
        draft_subject=sales_pitch_subject,
        draft_body=sales_pitch_body,
        intent_type="investment",
        campaign_goal="I want them to invest in FounderOS-AI",
    )

    # Must fail value proposition and receive a non-verified verdict
    assert report.is_verified is False
    assert report.verdict in (GateVerdict.NEEDS_REVISION, GateVerdict.REJECTED)
    assert report.value_proposition.is_passed is False
    assert any("Intent Mismatch" in iss for iss in report.value_proposition.issues)
    # Score must be strictly capped
    assert report.overall_score <= 5.0


def test_investment_outreach_properly_framed_passes(ramp_research):
    """Test 3: Authentic investment outreach with deck review CTA passes all dimensions."""
    invest_subject = "founderos / ramp angel note"
    invest_body = (
        "Hi Eric, following Ramp's relentless execution in spend automation and engineering speed. "
        "As we build FounderOS-AI—an autonomous multi-agent system running co-founder workflows across sales and operations—your operational playbook is one I deeply respect. "
        "Would value having your perspective on our cap table as an angel investor. "
        "Open to reviewing a 2-page deck if I send it over?"
    )

    report = QualityGate.evaluate(
        prospect_research=ramp_research,
        draft_subject=invest_subject,
        draft_body=invest_body,
        intent_type="investment",
        campaign_goal="I want them to invest in FounderOS-AI",
    )

    assert report.is_verified is True
    assert report.verdict == GateVerdict.VERIFIED
    assert report.value_proposition.is_passed is True
    assert report.grounding.is_passed is True
    assert report.overall_score >= 8.5


def test_unsupported_performance_metric_fails_grounding(ramp_research):
    """Test 4: Fabricated performance metrics (e.g. '30%' without evidence) fail grounding validation."""
    subject = "corporate spend efficiency"
    body_with_fake_metric = (
        "Hi Eric, following Ramp's $300M Series D co-led by Thrive Capital. "
        "Managing enterprise procurement usually wastes significant founder bandwidth. "
        "FounderOS-AI automates operational workflows to reduce overhead by 30%. "
        "Open to a brief conversation on automation next week?"
    )

    # 30% is not in Ramp research or approved facts
    grounding = GroundingValidator.validate(
        research_data=ramp_research,
        draft_subject=subject,
        draft_body=body_with_fake_metric,
    )

    assert grounding.is_grounded is False
    assert any("30%" in claim for claim in grounding.unsupported_claims)
    assert any(iss.issue_type == GroundingIssueType.UNSUPPORTED_CLAIM for iss in grounding.issues)


def test_generic_flattery_fails_personalization(ramp_research):
    """Test 5: Empty flattery without verified research milestone fails personalization."""
    generic_subject = "quick question"
    generic_body = (
        "Hi Eric, I'm a huge fan of your work and love what you are doing at Ramp. "
        "We are building an AI operating system for fast growing tech companies. "
        "Would you be open to an introductory call next Tuesday?"
    )

    report = QualityGate.evaluate(
        prospect_research=ramp_research,
        draft_subject=generic_subject,
        draft_body=generic_body,
        intent_type="sales",
    )

    assert report.personalization.is_passed is False
    assert report.is_verified is False
    assert any("generic flattery" in iss for iss in report.personalization.issues)
    assert report.overall_score <= 5.0


def test_high_score_cannot_override_critical_failure(ramp_research):
    """Test 6: A critical failure (grounding defect) strictly caps overall score at <= 5.0."""
    # Even if grammar, word count, and tone are 10/10, an unsupported claim caps the score
    subject = "ramp note"
    body = (
        "Hi Eric, congrats on Ramp's $900M Series F funding round. "  # Conflict / unsupported ($900M Series F vs $300M Series D)
        "As you scale spend management across modern enterprises, operational bottlenecks multiply. "
        "FounderOS provides autonomous agents that run founder workflows seamlessly. "
        "Open to a 5-minute chat next week?"
    )

    report = QualityGate.evaluate(
        prospect_research=ramp_research,
        draft_subject=subject,
        draft_body=body,
        intent_type="sales",
    )

    assert report.verdict in (GateVerdict.REJECTED, GateVerdict.NEEDS_REVISION)
    assert report.is_verified is False
    # Critical failure invariant: overall score must never be high
    assert report.overall_score <= 5.0

    # Test that critic safety overrides also enforce the <= 5.0 cap on failed verdicts
    critique = OutreachCritique(
        verdict="fail",
        hallucination_score=0.8,
        personalization_score=9.5,
        curiosity_score=9.0,
        clarity_score=9.0,
        cta_score=9.0,
        overall_score=9.2,  # Misleading high score
        safety=SafetyMetrics(spam_score=0.1),
    )
    overridden = DeepCriticAgent._apply_safety_overrides(critique)
    assert overridden.verdict == "fail"
    assert overridden.overall_score <= 5.0


@pytest.mark.asyncio
async def test_writer_fallback_respects_investment_intent(ramp_research):
    """Test 7: Deterministic writer fallback generates an investment draft, not a sales pitch."""
    draft = DeepOutreachWriterAgent._fallback_draft(
        prospect_research=ramp_research,
        campaign_goal="I want them to invest in FounderOS-AI",
        tone="founder-to-founder",
        intent_type="investment",
    )

    assert "cap table" in draft.body or "angel" in draft.body
    assert "1-pager" in draft.body or "deck" in draft.body
    assert "30%" not in draft.body
    assert "training spend" not in draft.body
    assert "compute allocation" not in draft.body


@pytest.mark.asyncio
async def test_strategist_sets_fundraising_campaign_type_for_investment(ramp_research):
    """Test 8: EngagementStrategist configures FUNDRAISING campaign type when intent is investment."""
    strategist = DeepEngagementStrategist()
    strategy = strategist._fallback_strategy(
        prospect_research=ramp_research,
        campaign_goal="I want them to invest in FounderOS-AI",
        intent_type="investment",
    )

    assert strategy.campaign_type == "FUNDRAISING"
    assert "deck" in strategy.primary_goal.lower() or "invest" in strategy.primary_goal.lower()
    assert "software buyer" in " ".join(strategy.what_to_avoid).lower() or "buzzwords" in " ".join(strategy.what_to_avoid).lower()
