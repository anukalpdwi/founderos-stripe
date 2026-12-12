"""
Regression Tests for Task F: Layer 2 Intelligence — Research Normalization & Output Grounding

Acceptance Criteria:
1. Research schema: Consistent company, person, event, date, and source fields
2. Evidence provenance: Each important factual claim references its source URL and supporting excerpt
3. Writer context: Receives a compact research brief, not raw search dumps
4. Grounding validator: Flags unsupported, conflicting, stale, or missing evidence
5. Failure handling: Continues safely or reports insufficient evidence without inventing facts
6. Latency: Measures the additional time introduced by grounding (< 20ms deterministic check)
"""

import pytest
import time
from app.agents.research_agent import (
    ProspectResearch,
    EvidenceProvenance,
    FactualEvent,
    generate_compact_research_brief,
    safe_prospect_from_dict,
)
from app.intelligence.grounding_validator import (
    GroundingValidator,
    GroundingIssueType,
    GroundingResult,
)


@pytest.fixture
def sarvam_research():
    return ProspectResearch(
        company_name="Sarvam AI",
        prospect_name="Vivek Raghavan",
        prospect_role="Co-founder",
        industry="Artificial Intelligence",
        company_size="50-100",
        company_summary="Sarvam AI is developing full-stack sovereign generative AI models and platforms tailored for Indian languages.",
        recent_triggers=[
            "Raised $41M in Series A funding led by Lightspeed Venture Partners",
            "Launched Sarvam-1 open language model for 10 Indian languages",
        ],
        evidence=[
            EvidenceProvenance(
                source_url="https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
                title="Sarvam AI raises $41M Series A for Indian LLMs",
                excerpt="Sarvam AI announced a $41M Series A funding round led by Lightspeed with participation from Peak XV Partners and Khosla Ventures.",
                published_date="2023-12-07",
                fact_type="funding",
                verified=True,
            ),
            EvidenceProvenance(
                source_url="https://sarvam.ai/blog/sarvam-1-release",
                title="Introducing Sarvam 1: Indic LLM",
                excerpt="Sarvam 1 is a 2B parameter foundational language model optimized for Indian languages, trained from scratch.",
                published_date="2024-08-15",
                fact_type="product",
                verified=True,
            ),
        ],
        events=[
            FactualEvent(
                event_name="Series A Funding",
                date="2023-12-07",
                description="Raised $41M Series A led by Lightspeed.",
                source_url="https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
                excerpt="Raised $41M Series A led by Lightspeed.",
                event_type="funding",
            )
        ],
        sources_used=[
            "https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
            "https://sarvam.ai/blog/sarvam-1-release",
        ],
    )


def test_supported_claims_pass(sarvam_research):
    """Test 1: Draft with claims matching research evidence passes grounding validation."""
    subject = "sarvam ai foundational models"
    body = (
        "Hi Vivek, saw Sarvam AI's $41M Series A announcement led by Lightspeed. "
        "Your work with Sarvam-1 on Indian language models is impressive. "
        "Open to exploring enterprise evaluation datasets?"
    )

    result: GroundingResult = GroundingValidator.validate(
        research_data=sarvam_research,
        draft_subject=subject,
        draft_body=body,
    )

    assert result.is_grounded is True
    assert result.grounding_score >= 8.0
    assert len(result.conflicting_facts) == 0
    assert len(result.unsupported_claims) == 0
    assert len(result.supported_claims) >= 2  # $41M and Series A
    assert result.latency_ms < 20.0  # Must be fast and deterministic


def test_unsupported_claims_flagged(sarvam_research):
    """Test 2: Draft claiming completely unevidenced figures is flagged as unsupported."""
    subject = "sarvam ai growth"
    body = (
        "Hi Vivek, congrats on reaching $95M in annual recurring revenue and "
        "closing 500 enterprise customers across the region. Let's chat."
    )

    result = GroundingValidator.validate(
        research_data=sarvam_research,
        draft_subject=subject,
        draft_body=body,
    )

    assert result.is_grounded is False
    assert any(i.issue_type == GroundingIssueType.UNSUPPORTED_CLAIM for i in result.issues)
    assert any("95" in c for c in result.unsupported_claims)


def test_conflicting_sources_flagged(sarvam_research):
    """Test 3: Draft claiming Series B or $100M when evidence says Series A / $41M is flagged as conflicting."""
    subject = "series b expansion"
    body = (
        "Hi Vivek, saw Sarvam AI's $100M Series B funding round announced recently. "
        "Would love to connect regarding your infrastructure needs."
    )

    result = GroundingValidator.validate(
        research_data=sarvam_research,
        draft_subject=subject,
        draft_body=body,
    )

    assert result.is_grounded is False
    assert len(result.conflicting_facts) > 0
    assert any(i.issue_type == GroundingIssueType.CONFLICTING_DATA for i in result.issues)
    assert any("Series B" in cf or "100" in cf for cf in result.conflicting_facts)


def test_missing_sources_flagged():
    """Test 4: Draft making specific factual claims when research has zero sources is flagged."""
    unverified_research = ProspectResearch(
        company_name="Stealth AI",
        prospect_name="Founder",
        company_summary="AI startup",
        evidence=[],
        events=[],
        sources_used=[],  # Zero sources
    )

    subject = "funding update"
    body = "Congrats on raising $25M in Series A funding last month."

    result = GroundingValidator.validate(
        research_data=unverified_research,
        draft_subject=subject,
        draft_body=body,
    )

    assert result.is_grounded is False
    assert any(i.issue_type == GroundingIssueType.MISSING_SOURCE for i in result.issues)
    assert len(result.missing_sources) > 0


def test_grounding_latency_bounded(sarvam_research):
    """Test 5: Grounding validator executes well within latency bounds (< 20ms)."""
    subject = "sovereign indian ai"
    body = "Hi Vivek, congrats on the $41M Series A for Sarvam AI. Exploring Indic benchmarks?"

    t0 = time.perf_counter()
    result = GroundingValidator.validate(sarvam_research, subject, body)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert elapsed_ms < 20.0
    assert result.latency_ms < 20.0


def test_compact_research_brief_generation(sarvam_research):
    """Test 6: Writer context receives a compact, structured brief, not raw dumps."""
    brief = generate_compact_research_brief(sarvam_research)

    assert "COMPACT RESEARCH BRIEF: Sarvam AI | Vivek Raghavan (Co-founder)" in brief
    assert "VERIFIED EVENTS & MILESTONES:" in brief
    assert "https://techcrunch.com/2023/12/07/sarvam-ai-series-a/" in brief
    assert "VERIFIED EVIDENCE & CITATIONS:" in brief
    assert "VERIFIED SOURCES:" in brief
    # Ensure it's compact and readable, not raw unparsed JSON
    assert len(brief.splitlines()) < 40


def test_prospect_research_pydantic_none_safety():
    """Test 7: Schema None-safety: Coerces None in all fields without raising ValidationError."""
    dirty_data = {
        "company_name": None,
        "company_summary": None,
        "industry": None,
        "evidence": None,
        "events": None,
        "sources_used": None,
        "evidence_coverage_score": None,
        "recent_triggers": None,
        "pain_points": None,
    }

    model = safe_prospect_from_dict(dirty_data)
    assert model.company_name == ""
    assert model.company_summary == ""
    assert model.industry == ""
    assert model.evidence == []
    assert model.events == []
    assert model.sources_used == []
    assert model.evidence_coverage_score == 1.0
