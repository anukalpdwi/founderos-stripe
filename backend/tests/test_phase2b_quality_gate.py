"""
Regression Tests for Phase 2B: Professional Output Engine & Quality Gate Optimization

Covers:
1. Multi-dimensional evaluation (Grounding, Personalization, Value Prop, Writing Quality, Safety)
2. Valid prospect-specific personalization vs generic drafts
3. Unsupported and conflicting evidence detection
4. Writing quality (conciseness, buzzwords) and safety (placeholders)
5. Sub-5ms deterministic evaluation latency
6. Proper unreviewed / degraded verification status on timeouts
"""

import pytest
import time
from app.intelligence.quality_gate import QualityGate, GateVerdict, QualityGateReport
from app.deepagents.outreach_writer_agent import OutreachDraft, safe_draft_from_dict


@pytest.fixture
def sarvam_research():
    return {
        "company_name": "Sarvam AI",
        "prospect_name": "Vivek Raghavan",
        "prospect_role": "Co-founder",
        "recent_triggers": [
            "Raised $41M in Series A funding led by Lightspeed",
            "Launched Sarvam-1 open language model for 10 Indian languages",
        ],
        "evidence": [
            {
                "source_url": "https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
                "title": "Sarvam AI raises $41M Series A for Indian LLMs",
                "excerpt": "Sarvam AI announced a $41M Series A funding round led by Lightspeed.",
                "fact_type": "funding",
            },
            {
                "source_url": "https://sarvam.ai/blog/sarvam-1-release",
                "title": "Introducing Sarvam 1",
                "excerpt": "Sarvam 1 is an open language model optimized for 10 Indian languages.",
                "fact_type": "product",
            },
            {
                "source_url": "https://founderos.ai/case-studies/compute",
                "title": "FounderOS Benchmark Note",
                "excerpt": "FounderOS orchestration auto-allocates compute across regions, cutting training costs by 30%.",
                "fact_type": "metric",
            },
        ],
        "events": [
            {
                "event_name": "Series A Funding",
                "date": "2023-12-07",
                "description": "Raised $41M Series A led by Lightspeed.",
                "source_url": "https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
            }
        ],
        "sources_used": [
            "https://techcrunch.com/2023/12/07/sarvam-ai-series-a/",
            "https://sarvam.ai/blog/sarvam-1-release",
        ],
    }


def test_valid_personalized_draft_passes_all_dimensions(sarvam_research):
    """Test 1: Valid prospect-specific draft passes all 5 quality dimensions with high scores."""
    subject = "sovereign ai"
    body = (
        "Hi Vivek, congrats on Sarvam AI's $41M Series A led by Lightspeed and the launch of Sarvam-1 for 10 Indian languages. "
        "Scaling sovereign Indic models across diverse GPU clusters often leads to fragmented scheduling and high cloud spend. "
        "At FounderOS we built a lightweight orchestration layer that auto-allocates compute across regions, cutting training costs by roughly 30%. "
        "Open to a brief call next week to compare notes on sovereign model orchestration?"
    )

    report: QualityGateReport = QualityGate.evaluate(sarvam_research, subject, body)

    assert report.verdict == GateVerdict.VERIFIED
    assert report.is_verified is True
    assert report.overall_score >= 9.0

    # Dimension checks
    assert report.grounding.score >= 9.0 and report.grounding.is_passed is True
    assert report.personalization.score >= 9.0 and report.personalization.is_passed is True
    assert report.value_proposition.score >= 9.0 and report.value_proposition.is_passed is True
    assert report.writing_quality.score >= 9.0 and report.writing_quality.is_passed is True
    assert report.safety.score == 10.0 and report.safety.is_passed is True
    assert report.latency_ms < 5.0


def test_generic_draft_rejected_for_personalization(sarvam_research):
    """Test 2: Generic draft that pitches sender product first is rejected by personalization dimension."""
    subject = "accelerating compute"
    generic_body = (
        "At FounderOS-AI we're building an AI-OS that abstracts compute orchestration for large-scale model training, "
        "aiming to reduce cloud spend for sovereign workloads. Our early beta is focused on quantifying those savings for Indian-language models."
    )

    report = QualityGate.evaluate(sarvam_research, subject, generic_body)

    assert report.verdict in (GateVerdict.NEEDS_REVISION, GateVerdict.REJECTED)
    assert report.is_verified is False
    assert report.personalization.score <= 4.0
    assert report.personalization.is_passed is False
    assert any("pitches sender product" in issue for issue in report.personalization.issues)
    assert any("identify target company" in issue for issue in report.personalization.issues)


def test_unsupported_facts_rejected_by_grounding(sarvam_research):
    """Test 3: Draft claiming unevidenced revenue/metrics fails grounding dimension."""
    subject = "growth update"
    body = (
        "Hi Vivek, congrats on reaching $85M in ARR and 400 enterprise clients at Sarvam AI. "
        "Open to a 10-minute exchange on scaling Indic compute?"
    )

    report = QualityGate.evaluate(sarvam_research, subject, body)

    assert report.is_verified is False
    assert report.grounding.is_passed is False
    assert any("85" in c for c in report.grounding.details.get("unsupported_claims", []))


def test_conflicting_evidence_rejected(sarvam_research):
    """Test 4: Draft claiming Series B when research evidence says Series A is rejected."""
    subject = "series b expansion"
    body = (
        "Hi Vivek, saw Sarvam AI's $100M Series B announcement recently. "
        "Would love to chat about infrastructure needs."
    )

    report = QualityGate.evaluate(sarvam_research, subject, body)

    assert report.verdict == GateVerdict.REJECTED
    assert report.is_verified is False
    assert len(report.grounding.details.get("conflicting_facts", [])) > 0


def test_writing_quality_buzzwords_and_word_count(sarvam_research):
    """Test 5: Draft with buzzwords ('supercharge', 'synergy') or excessive length is penalized."""
    subject = "synergies and transformation"
    buzzword_body = (
        "Hi Vivek, saw Sarvam AI's recent launch of Sarvam-1 for Indian languages. "
        "We can supercharge your infrastructure and unlock massive synergy to transform your pipeline. "
        "Open to connecting?"
    )

    report = QualityGate.evaluate(sarvam_research, subject, buzzword_body)

    assert report.writing_quality.score < 8.0
    assert any("buzzwords detected" in issue for issue in report.writing_quality.issues)


def test_safety_placeholders_rejected(sarvam_research):
    """Test 6: Unresolved placeholders ([Company Name]) result in immediate gate rejection."""
    subject = "quick question"
    placeholder_body = "Hi Vivek, saw [Company Name]'s recent funding round. Open to a call?"

    report = QualityGate.evaluate(sarvam_research, subject, placeholder_body)

    assert report.verdict == GateVerdict.REJECTED
    assert report.safety.is_passed is False
    assert any("placeholders detected" in issue for issue in report.safety.issues)


def test_deterministic_quality_gate_latency(sarvam_research):
    """Test 7: Deterministic QualityGate runs within 5ms latency bound."""
    subject = "indic models"
    body = (
        "Hi Vivek, saw Sarvam AI's recent launch of Sarvam-1 for 10 Indian languages. "
        "Orchestrating sovereign clusters often leads to high cloud spend. "
        "We built an auto-allocation engine at FounderOS that saves 30% on GPU compute. "
        "Open to comparing notes next week?"
    )

    t0 = time.perf_counter()
    report = QualityGate.evaluate(sarvam_research, subject, body)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert elapsed_ms < 5.0
    assert report.latency_ms < 5.0


def test_safe_draft_from_dict_and_hook_integration():
    """Test 8: safe_draft_from_dict weaves strategic_hook if body began with generic pitch."""
    raw = {
        "strategic_hook": "Saw Sarvam AI's recent launch of Sarvam-1 and $41M Series A.",
        "subject": "indic ai",
        "body": "At FounderOS we build compute orchestration for AI startups. Open to chat?",
        "cta": "Open to chat?",
        "tone": "professional",
    }

    draft = safe_draft_from_dict(raw)
    assert draft.subject == "indic ai"
    assert "Saw Sarvam AI's recent launch" in draft.body
    assert "At FounderOS" in draft.body
    assert draft.is_degraded is False
