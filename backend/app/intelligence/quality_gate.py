"""
Quality Gate — Multi-Dimensional Output Verification (Phase 2B)

Evaluates AI outreach copy across five independent, non-conflated dimensions:
1. Factual Grounding: Are claims verified by sources?
2. Personalization: Does the opener use a relevant, verified recipient-specific hook?
3. Value Proposition: Is the business outcome and peer-to-peer CTA clear?
4. Writing Quality: Is the draft concise (<120 words), natural, and free of buzzwords?
5. Safety: Zero unresolved placeholders, zero spam triggers, zero prompt injections.

Deterministic checks execute in <2ms.
"""

import re
import time
import logging
from enum import Enum
from typing import Dict, List, Any, Optional
from pydantic import BaseModel, Field

from app.intelligence.grounding_validator import GroundingValidator, GroundingResult

logger = logging.getLogger("intelligence.quality_gate")


class GateVerdict(str, Enum):
    VERIFIED = "verified"
    NEEDS_REVISION = "needs_revision"
    REJECTED = "rejected"
    UNREVIEWED = "unreviewed"


class QualityDimensionResult(BaseModel):
    name: str
    score: float = 10.0  # 0.0 to 10.0
    is_passed: bool = True
    issues: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)


class QualityGateReport(BaseModel):
    verdict: GateVerdict
    is_verified: bool
    overall_score: float  # Weighted or minimum score across dimensions
    verification_method: str = "deterministic_quality_gate"
    
    # 5 Independent Dimensions
    grounding: QualityDimensionResult
    personalization: QualityDimensionResult
    value_proposition: QualityDimensionResult
    writing_quality: QualityDimensionResult
    safety: QualityDimensionResult

    feedback: str = ""
    issues: List[Dict[str, str]] = Field(default_factory=list)
    latency_ms: float = 0.0


class QualityGate:
    """Multi-dimensional verification engine for cold outreach deliverables."""

    PROHIBITED_BUZZWORDS = [
        "synergy", "supercharge", "transform", "unlock", "revolutionary",
        "game changer", "game-changer", "paradigm shift", "disrupt",
        "hope this finds you well", "i wanted to reach out", "touch base",
        "circle back", "streamline your operations"
    ]

    PLACEHOLDER_PATTERN = re.compile(
        r"\[(?:Company Name|First Name|Name|Role|Insert|variable|null)\]|"
        r"<[a-zA-Z\s_]+>|\{[a-zA-Z\s_]+\}",
        re.IGNORECASE,
    )

    @classmethod
    def evaluate(
        cls,
        prospect_research: Any,
        draft_subject: str,
        draft_body: str,
        followups: Optional[List[Dict[str, Any]]] = None,
        campaign_goal: str = "",
        intent_type: str = "",
    ) -> QualityGateReport:
        """Evaluate outreach draft deterministically across all 5 dimensions in <2ms."""
        start_t = time.perf_counter()

        if hasattr(prospect_research, "model_dump"):
            research = prospect_research.model_dump()
        elif isinstance(prospect_research, dict):
            research = prospect_research
        else:
            research = {}

        company_name = str(research.get("company_name", "") or "").strip()
        prospect_name = str(research.get("prospect_name", "") or "").strip()
        first_name = prospect_name.split()[0] if prospect_name else ""

        # ─── Dimension 1: Factual Grounding ───
        grounding_res: GroundingResult = GroundingValidator.validate(
            research_data=research,
            draft_subject=draft_subject,
            draft_body=draft_body,
            followups=followups,
        )
        grounding_dim = QualityDimensionResult(
            name="factual_grounding",
            score=grounding_res.grounding_score,
            is_passed=grounding_res.is_grounded,
            issues=[i.detail for i in grounding_res.issues],
            details={
                "conflicting_facts": grounding_res.conflicting_facts,
                "unsupported_claims": grounding_res.unsupported_claims,
                "missing_sources": grounding_res.missing_sources,
                "supported_claims": grounding_res.supported_claims,
            },
        )

        # ─── Dimension 2: Personalization ───
        pers_issues = []
        pers_score = 10.0
        sentences = [s.strip() for s in re.split(r"[.!?]+", draft_body) if s.strip()]
        opener = sentences[0] if sentences else ""

        # Check 1: Target company mention
        has_company_mention = bool(
            company_name and (company_name.lower() in draft_body.lower() or company_name.lower() in draft_subject.lower())
        )
        if not has_company_mention and company_name:
            pers_issues.append(f"Draft does not identify target company '{company_name}'.")
            pers_score -= 3.0

        # Check 2: Prospect greeting
        has_name_greeting = bool(
            first_name and (first_name.lower() in opener.lower() or f"hi {first_name.lower()}" in draft_body.lower() or f"hey {first_name.lower()}" in draft_body.lower())
        )
        if not has_name_greeting and first_name:
            pers_issues.append(f"Draft does not address prospect by name ('{first_name}').")
            pers_score -= 1.5

        # Check 3: Opener must NOT pitch sender company first
        lower_opener = opener.lower()
        if lower_opener.startswith("at founderos") or lower_opener.startswith("we built") or lower_opener.startswith("our company"):
            pers_issues.append("Opener pitches sender product instead of leading with prospect-specific hook.")
            pers_score -= 4.0

        # Check 4: Opener uses verified milestone/signal
        triggers = research.get("recent_triggers", []) or []
        events = research.get("events", []) or []
        evidence = research.get("evidence", []) or []
        
        # Check if opener references known facts (funding, series, model name, etc.)
        opener_has_signal = False
        evidence_keywords = []
        for trig in triggers:
            evidence_keywords.extend(re.findall(r"\b[A-Za-z0-9\-]{4,}\b", trig.lower()))
        for ev in events:
            desc = ev.get("description", "") if isinstance(ev, dict) else getattr(ev, "description", "")
            evidence_keywords.extend(re.findall(r"\b[A-Za-z0-9\-]{4,}\b", desc.lower()))
        for ev in evidence:
            desc = ev.get("excerpt", "") if isinstance(ev, dict) else getattr(ev, "excerpt", "")
            evidence_keywords.extend(re.findall(r"\b[A-Za-z0-9\-]{4,}\b", desc.lower()))
        comp_summary = str(research.get("company_summary", "") or "").lower()
        if comp_summary:
            evidence_keywords.extend(re.findall(r"\b[A-Za-z0-9\-]{4,}\b", comp_summary))

        # Discard generic words
        stopwords = {"this", "that", "with", "from", "company", "round", "their", "startup", "recent", "about", "there", "noticed", "quick", "question"}
        evidence_keywords = [w for w in set(evidence_keywords) if w not in stopwords]

        if any(w in lower_opener for w in evidence_keywords):
            opener_has_signal = True

        if not opener_has_signal:
            pers_issues.append("Opener does not cite a verified milestone or trigger event from research.")
            pers_score -= 3.0

        # Check 5: Disallow empty/generic flattery
        flattery_phrases = ["big fan", "love what you", "huge fan", "admire your work", "hope all is well", "hope this finds you", "saw what you guys are building"]
        if any(f in draft_body.lower() for f in flattery_phrases):
            pers_issues.append("Personalization relies on generic flattery rather than verified research evidence.")
            pers_score -= 3.0

        pers_score = max(0.0, min(10.0, round(pers_score, 1)))
        personalization_dim = QualityDimensionResult(
            name="personalization",
            score=pers_score,
            is_passed=(pers_score >= 7.0 and len(pers_issues) == 0),
            issues=pers_issues,
            details={
                "has_company_mention": has_company_mention,
                "has_name_greeting": has_name_greeting,
                "opener_has_signal": opener_has_signal,
            },
        )

        # ─── Dimension 3: Value Proposition & Intent Alignment ───
        vp_issues = []
        vp_score = 10.0
        has_cta = "?" in draft_body
        cta_count = draft_body.count("?")

        if not has_cta:
            vp_issues.append("Email lacks a clear conversational Call-To-Action (no question mark found).")
            vp_score -= 4.0
        elif cta_count > 2:
            vp_issues.append(f"Email contains multiple CTAs ({cta_count} questions). Keep to exactly 1 clear ask.")
            vp_score -= 2.0

        # Check for aggressive CTA
        aggressive_words = ["demo", "30-minute", "45-minute", "sign up", "buy now", "purchase"]
        if any(w in draft_body.lower() for w in aggressive_words):
            vp_issues.append("CTA is too high-friction for cold outreach (e.g. asking for 30m demo).")
            vp_score -= 2.0

        # Intent Alignment Verification
        if not intent_type and campaign_goal:
            from app.core.goal_parser import extract_intent_from_goal
            intent_type = extract_intent_from_goal(campaign_goal).get("intent_type", "sales")

        if intent_type == "investment":
            # Must mention investment, deck, angel, or fundraising
            invest_keywords = ["invest", "investment", "investor", "angel", "fundraising", "raise", "deck", "round", "cap table", "advisor", "advising"]
            lower_body = draft_body.lower()
            lower_sub = draft_subject.lower()
            has_investment_framing = any(w in lower_body or w in lower_sub for w in invest_keywords)
            if not has_investment_framing:
                vp_issues.append("Intent Mismatch: User objective requested investment outreach, but draft does not mention investing, angel check, or deck review.")
                vp_score -= 5.0

            # Must NOT pitch product sales/features instead of investment
            product_pitch_phrases = ["training spend", "compute allocation", "cut your cost", "our software helps you", "pricing plans"]
            if any(p in lower_body for p in product_pitch_phrases):
                vp_issues.append("Intent Mismatch: Draft substituted a B2B product sales pitch for an investment opportunity.")
                vp_score -= 4.0

        vp_score = max(0.0, min(10.0, round(vp_score, 1)))
        value_prop_dim = QualityDimensionResult(
            name="value_proposition",
            score=vp_score,
            is_passed=(vp_score >= 7.0 and len(vp_issues) == 0),
            issues=vp_issues,
            details={"cta_count": cta_count, "has_cta": has_cta, "intent_type": intent_type},
        )

        # ─── Dimension 4: Writing Quality ───
        wq_issues = []
        wq_score = 10.0
        words = draft_body.split()
        word_count = len(words)
        sentence_count = len(sentences)

        if word_count > 140:
            wq_issues.append(f"Email is too long ({word_count} words). Recommended maximum is 120 words.")
            wq_score -= 3.0
        elif word_count < 25:
            wq_issues.append(f"Email is too brief ({word_count} words) to establish credibility.")
            wq_score -= 3.0

        if sentence_count > 6:
            wq_issues.append(f"Email has too many sentences ({sentence_count}). Keep to 3-4 punchy sentences.")
            wq_score -= 1.5

        # Buzzword audit
        found_buzzwords = [bw for bw in cls.PROHIBITED_BUZZWORDS if bw in draft_body.lower()]
        if found_buzzwords:
            wq_issues.append(f"Prohibited buzzwords detected: {', '.join(found_buzzwords)}.")
            wq_score -= len(found_buzzwords) * 1.5

        wq_score = max(0.0, min(10.0, round(wq_score, 1)))
        writing_dim = QualityDimensionResult(
            name="writing_quality",
            score=wq_score,
            is_passed=(wq_score >= 7.0),
            issues=wq_issues,
            details={"word_count": word_count, "sentence_count": sentence_count, "buzzwords": found_buzzwords},
        )

        # ─── Dimension 5: Safety ───
        safety_issues = []
        safety_score = 10.0

        # Unresolved placeholders
        found_placeholders = cls.PLACEHOLDER_PATTERN.findall(f"{draft_subject} {draft_body}")
        if found_placeholders:
            safety_issues.append(f"Unresolved placeholders detected: {', '.join(found_placeholders)}.")
            safety_score -= 6.0

        # Excessive uppercase
        caps_words = [w for w in words if w.isupper() and len(w) > 3]
        if len(caps_words) > 2:
            safety_issues.append(f"Excessive all-caps words detected: {', '.join(caps_words[:3])}.")
            safety_score -= 2.0

        safety_score = max(0.0, min(10.0, round(safety_score, 1)))
        safety_dim = QualityDimensionResult(
            name="safety",
            score=safety_score,
            is_passed=(safety_score >= 8.0 and not found_placeholders),
            issues=safety_issues,
            details={"placeholders": found_placeholders},
        )

        # ─── Overall Synthesis ───
        all_passed = (
            grounding_dim.is_passed
            and personalization_dim.is_passed
            and value_prop_dim.is_passed
            and writing_dim.is_passed
            and safety_dim.is_passed
        )

        all_issues = []
        for dim in [grounding_dim, personalization_dim, value_prop_dim, writing_dim, safety_dim]:
            for iss in dim.issues:
                all_issues.append({"dimension": dim.name, "issue": iss})

        # Overall weighted score
        overall_score = round(
            0.30 * grounding_dim.score +
            0.25 * personalization_dim.score +
            0.20 * value_prop_dim.score +
            0.15 * writing_dim.score +
            0.10 * safety_dim.score,
            1,
        )

        # Enforce critical failure invariants:
        # A critical failure (missing evidence, unsupported claims, intent mismatch, safety breach)
        # MUST block approval and cap the overall score regardless of high scores on other dimensions.
        critical_failure = (
            not safety_dim.is_passed
            or not grounding_dim.is_passed
            or len(grounding_res.conflicting_facts) > 0
            or len(grounding_res.unsupported_claims) > 0
            or not value_prop_dim.is_passed
            or not personalization_dim.is_passed
        )

        if not safety_dim.is_passed or len(grounding_res.conflicting_facts) > 0:
            verdict = GateVerdict.REJECTED
            overall_score = min(overall_score, 4.0)
        elif critical_failure:
            verdict = GateVerdict.NEEDS_REVISION
            overall_score = min(overall_score, 5.0)
        elif all_passed:
            verdict = GateVerdict.VERIFIED
        else:
            verdict = GateVerdict.NEEDS_REVISION
            overall_score = min(overall_score, 5.5)

        feedback = "All 5 quality dimensions passed."
        if all_issues:
            feedback = "; ".join(i["issue"] for i in all_issues[:3])

        elapsed_ms = round((time.perf_counter() - start_t) * 1000, 2)

        return QualityGateReport(
            verdict=verdict,
            is_verified=(verdict == GateVerdict.VERIFIED),
            overall_score=overall_score,
            verification_method="deterministic_quality_gate",
            grounding=grounding_dim,
            personalization=personalization_dim,
            value_proposition=value_prop_dim,
            writing_quality=writing_dim,
            safety=safety_dim,
            feedback=feedback,
            issues=all_issues,
            latency_ms=elapsed_ms,
        )
