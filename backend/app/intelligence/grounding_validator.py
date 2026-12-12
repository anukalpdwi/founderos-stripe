"""
Grounding Validator — Layer 2 Intelligence (Task F)

Ensures that AI outreach drafts are strictly anchored to verified research evidence.
Performs fast, deterministic verification of:
1. Source presence & provenance coverage
2. Quantitative figures (funding amounts, valuations, metrics)
3. Milestones & funding rounds (Series A vs Series B conflict detection)
4. Dates and temporal references
5. Entity alignment (company & prospect attribution)

Non-negotiable principle: A keyword match is not proof of grounding.
Flags unsupported, conflicting, stale, or missing evidence in <5ms.
"""

import re
import time
import logging
from enum import Enum
from typing import Dict, List, Any, Optional, Set
from pydantic import BaseModel, Field

logger = logging.getLogger("intelligence.grounding")


class GroundingIssueType(str, Enum):
    UNSUPPORTED_CLAIM = "unsupported_claim"
    CONFLICTING_DATA = "conflicting_data"
    STALE_OR_INVALID_DATE = "stale_or_invalid_date"
    MISSING_SOURCE = "missing_source"
    ENTITY_MISMATCH = "entity_mismatch"


class GroundingIssue(BaseModel):
    issue_type: GroundingIssueType
    claim: str
    detail: str
    severity: str = "high"  # high | medium | low


class GroundingResult(BaseModel):
    is_grounded: bool
    grounding_score: float = 10.0  # 0.0 to 10.0
    issues: List[GroundingIssue] = Field(default_factory=list)
    unsupported_claims: List[str] = Field(default_factory=list)
    conflicting_facts: List[str] = Field(default_factory=list)
    missing_sources: List[str] = Field(default_factory=list)
    supported_claims: List[str] = Field(default_factory=list)
    latency_ms: float = 0.0


class GroundingValidator:
    """Fast, deterministic validator for factual grounding in outreach copy."""

    # Regex patterns for factual assertions
    MONEY_PATTERN = re.compile(
        r"(?:[\$€£]|INR|Rs\.?)\s*(\d+(?:\.\d+)?)\s*(?:billion|million|[bBmMkK]|cr|crore)?|"
        r"(\d+(?:\.\d+)?)\s*(?:billion|million|cr|crore)\s*(?:dollars|USD|INR)?",
        re.IGNORECASE,
    )
    ROUND_PATTERN = re.compile(
        r"\b(Series\s+[A-F]|Seed(?:\s+round)?|Pre-seed|Angel\s+round|Growth\s+round)\b",
        re.IGNORECASE,
    )
    YEAR_PATTERN = re.compile(r"\b(20[12]\d)\b")
    METRIC_PATTERN = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:%|x\b|percent\b)", re.IGNORECASE)
    COUNT_METRIC_PATTERN = re.compile(
        r"\b(\d+(?:,\d+)?)\s*(?:enterprise customers|customers|clients|users|engineers|employees|contracts|accounts)\b",
        re.IGNORECASE,
    )

    @classmethod
    def validate(
        cls,
        research_data: Any,
        draft_subject: str,
        draft_body: str,
        followups: Optional[List[Dict[str, Any]]] = None,
    ) -> GroundingResult:
        """Deterministically validate an outreach draft against verified research evidence.

        Parameters
        ----------
        research_data : ProspectResearch | dict
            Structured research output with evidence and events.
        draft_subject : str
            Email subject line.
        draft_body : str
            Email body text.
        followups : list of dict, optional
            Follow-up email bodies if present.

        Returns
        -------
        GroundingResult
            Score, boolean verdict, list of issues, and execution latency.
        """
        start_t = time.perf_counter()

        if hasattr(research_data, "model_dump"):
            research = research_data.model_dump()
        elif isinstance(research_data, dict):
            research = research_data
        else:
            research = {}

        # 1. Compile draft text corpus
        draft_corpus = f"{draft_subject} {draft_body}"
        if followups:
            for fu in followups:
                if isinstance(fu, dict):
                    draft_corpus += f" {fu.get('subject', '')} {fu.get('body', '')}"

        # 2. Compile research evidence corpus
        evidence_list = research.get("evidence", []) or []
        events_list = research.get("events", []) or []
        sources_used = research.get("sources_used", []) or []
        company_summary = research.get("company_summary", "") or ""
        triggers = research.get("recent_triggers", []) or []
        company_name = research.get("company_name", "") or ""

        # Aggregate all verified textual evidence
        evidence_texts = [company_summary]
        evidence_texts.extend(triggers)

        for ev in evidence_list:
            if isinstance(ev, dict):
                evidence_texts.append(ev.get("title", ""))
                evidence_texts.append(ev.get("excerpt", ""))
            elif hasattr(ev, "excerpt"):
                evidence_texts.append(getattr(ev, "title", ""))
                evidence_texts.append(getattr(ev, "excerpt", ""))

        for evt in events_list:
            if isinstance(evt, dict):
                evidence_texts.append(evt.get("event_name", ""))
                evidence_texts.append(evt.get("description", ""))
                evidence_texts.append(evt.get("excerpt", ""))
            elif hasattr(evt, "description"):
                evidence_texts.append(getattr(evt, "event_name", ""))
                evidence_texts.append(getattr(evt, "description", ""))

        full_evidence_corpus = " ".join(evidence_texts).lower()
        has_sources = len(sources_used) > 0 or len(evidence_list) > 0

        issues: List[GroundingIssue] = []
        unsupported: List[str] = []
        conflicting: List[str] = []
        missing_src: List[str] = []
        supported: List[str] = []

        # 3. Check Funding Rounds (e.g. Series A vs Series B)
        draft_rounds = [m.group(0).strip() for m in cls.ROUND_PATTERN.finditer(draft_corpus)]
        evidence_rounds = [m.group(0).strip() for m in cls.ROUND_PATTERN.finditer(full_evidence_corpus)]

        for d_round in draft_rounds:
            d_norm = d_round.lower()
            if not has_sources:
                issue = GroundingIssue(
                    issue_type=GroundingIssueType.MISSING_SOURCE,
                    claim=d_round,
                    detail=f"Funding round '{d_round}' claimed, but research contains zero verified sources.",
                    severity="high",
                )
                issues.append(issue)
                missing_src.append(d_round)
            elif any(d_norm in ev_r.lower() for ev_r in evidence_rounds):
                supported.append(d_round)
            else:
                # Round claimed in draft is not directly in evidence. Is there a conflicting round?
                if evidence_rounds:
                    conflicting_round = evidence_rounds[0]
                    issue = GroundingIssue(
                        issue_type=GroundingIssueType.CONFLICTING_DATA,
                        claim=d_round,
                        detail=f"Draft claims '{d_round}', but research evidence indicates '{conflicting_round}'.",
                        severity="high",
                    )
                    issues.append(issue)
                    conflicting.append(f"{d_round} vs {conflicting_round}")
                else:
                    issue = GroundingIssue(
                        issue_type=GroundingIssueType.UNSUPPORTED_CLAIM,
                        claim=d_round,
                        detail=f"Funding round '{d_round}' is not supported by any research evidence.",
                        severity="high",
                    )
                    issues.append(issue)
                    unsupported.append(d_round)

        # 4. Check Financial Figures (e.g. $41M, $95M ARR)
        draft_money = [m.group(0).strip() for m in cls.MONEY_PATTERN.finditer(draft_corpus)]
        evidence_money = [m.group(0).strip() for m in cls.MONEY_PATTERN.finditer(full_evidence_corpus)]

        for d_money in draft_money:
            # Normalize digits
            d_digits = re.sub(r"[^\d\.]", "", d_money)
            if not d_digits:
                continue

            if not has_sources:
                issue = GroundingIssue(
                    issue_type=GroundingIssueType.MISSING_SOURCE,
                    claim=d_money,
                    detail=f"Financial figure '{d_money}' claimed, but research contains zero verified source citations.",
                    severity="high",
                )
                issues.append(issue)
                missing_src.append(d_money)
                continue

            # Check if matching number exists in evidence
            matched = False
            for ev_m in evidence_money:
                ev_digits = re.sub(r"[^\d\.]", "", ev_m)
                if d_digits == ev_digits:
                    matched = True
                    break

            if matched:
                supported.append(d_money)
            else:
                # Distinguish between conflicting data (e.g. conflicting funding) vs unsupported claims (e.g. unevidenced revenue/ARR)
                lower_draft = draft_corpus.lower()
                is_revenue_claim = any(w in lower_draft for w in ["revenue", "arr", "mrr", "sales"])
                is_funding_claim = any(w in lower_draft for w in ["raised", "series", "seed", "round", "funding"])

                if is_funding_claim and evidence_money and not is_revenue_claim:
                    ev_fig = evidence_money[0]
                    issue = GroundingIssue(
                        issue_type=GroundingIssueType.CONFLICTING_DATA,
                        claim=d_money,
                        detail=f"Draft claims funding figure '{d_money}', but research evidence states '{ev_fig}'.",
                        severity="high",
                    )
                    issues.append(issue)
                    conflicting.append(f"{d_money} vs {ev_fig}")
                else:
                    issue = GroundingIssue(
                        issue_type=GroundingIssueType.UNSUPPORTED_CLAIM,
                        claim=d_money,
                        detail=f"Financial figure '{d_money}' is not supported by any research evidence.",
                        severity="high",
                    )
                    issues.append(issue)
                    unsupported.append(d_money)

        # 4b. Check Count & Scale Metrics (e.g. 500 enterprise customers, 10M users)
        count_matches = list(cls.COUNT_METRIC_PATTERN.finditer(draft_corpus))
        for cm in count_matches:
            c_text = cm.group(0).strip()
            c_num = cm.group(1).replace(",", "")
            # Word-boundary check to prevent e.g. "50" matching inside "500"
            has_count = bool(re.search(r'\b' + re.escape(c_num) + r'\b', full_evidence_corpus))
            if not has_count:
                issue = GroundingIssue(
                    issue_type=GroundingIssueType.UNSUPPORTED_CLAIM,
                    claim=c_text,
                    detail=f"Metric claim '{c_text}' is not supported by research evidence.",
                    severity="high",
                )
                issues.append(issue)
                unsupported.append(c_text)
            else:
                supported.append(c_text)

        # 4c. Check Percentage & Multiplier Metrics (e.g. 30%, 50%, 10x, 2x)
        metric_matches = list(cls.METRIC_PATTERN.finditer(draft_corpus))
        for mm in metric_matches:
            m_text = mm.group(0).strip()
            m_num = mm.group(1)
            # Use regex word boundary and unit check to avoid "30" matching inside "$300M" or "300"
            has_metric = bool(
                re.search(r'\b' + re.escape(m_num) + r'\s*(?:%|percent\b|x\b)', full_evidence_corpus, re.IGNORECASE)
            )
            if not has_metric:
                issue = GroundingIssue(
                    issue_type=GroundingIssueType.UNSUPPORTED_CLAIM,
                    claim=m_text,
                    detail=f"Performance metric claim '{m_text}' is not supported by verified research evidence or approved product facts.",
                    severity="high",
                )
                issues.append(issue)
                unsupported.append(m_text)
            else:
                supported.append(m_text)

        # 5. Check Dates & Temporal Validity
        current_year = 2026
        draft_years = [int(m.group(1)) for m in cls.YEAR_PATTERN.finditer(draft_corpus)]
        for yr in draft_years:
            if yr > current_year + 1:
                issue = GroundingIssue(
                    issue_type=GroundingIssueType.STALE_OR_INVALID_DATE,
                    claim=str(yr),
                    detail=f"Future date '{yr}' referenced in outreach copy.",
                    severity="medium",
                )
                issues.append(issue)
                unsupported.append(str(yr))
            elif str(yr) in full_evidence_corpus:
                supported.append(str(yr))

        # 6. Entity attribution check
        if company_name and len(company_name) > 2:
            if company_name.lower() not in draft_corpus.lower():
                # Allow partial match for composite names
                parts = company_name.lower().split()
                if not any(p in draft_corpus.lower() for p in parts if len(p) > 3):
                    issue = GroundingIssue(
                        issue_type=GroundingIssueType.ENTITY_MISMATCH,
                        claim=company_name,
                        detail=f"Target company '{company_name}' is not identified in the draft body.",
                        severity="medium",
                    )
                    issues.append(issue)

        # 7. Compute deterministic grounding score
        score = 10.0
        score -= len(conflicting) * 3.5
        score -= len(unsupported) * 2.0
        score -= len(missing_src) * 2.5
        for iss in issues:
            if iss.issue_type in (GroundingIssueType.STALE_OR_INVALID_DATE, GroundingIssueType.ENTITY_MISMATCH):
                score -= 1.0

        score = max(0.0, min(10.0, round(score, 1)))

        is_grounded = (len(conflicting) == 0) and (score >= 7.0) and (len(unsupported) == 0)

        elapsed_ms = round((time.perf_counter() - start_t) * 1000, 2)

        return GroundingResult(
            is_grounded=is_grounded,
            grounding_score=score,
            issues=issues,
            unsupported_claims=unsupported,
            conflicting_facts=conflicting,
            missing_sources=missing_src,
            supported_claims=supported,
            latency_ms=elapsed_ms,
        )
