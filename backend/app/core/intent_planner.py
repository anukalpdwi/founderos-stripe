"""
Semantic Intent & Execution Planner — Domain-agnostic goal understanding and scope enforcement.

Replaces naive keyword-bag routing with structured intent classification,
capability discovery from CapabilityRegistry, entity validation,
contextual reference resolution, and strict scope boundaries.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator

from app.core.capability_resolver import get_capability_registry
from app.core.goal_parser import extract_target_from_goal, _is_valid_entity_candidate
from app.core.task_context import Capability

logger = logging.getLogger("founderos.intent_planner")


class ExecutionPlan(BaseModel):
    """Validated execution plan produced before any agent runs."""
    capability: Capability
    deliverable_type: str = "direct_answer"  # lead_list | email_outreach | research_report | content_draft | direct_answer | clarification
    confidence: float = 0.85
    reasoning: str = ""
    authorized_actions: List[str] = Field(default_factory=list)
    forbidden_actions: List[str] = Field(default_factory=list)
    entities: Dict[str, Any] = Field(default_factory=dict)
    count: Optional[int] = None
    criteria: str = ""
    references_prior_context: bool = False
    needs_clarification: bool = False
    clarification_question: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_none_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            for field in ("deliverable_type", "reasoning", "criteria", "clarification_question"):
                if values.get(field) is None:
                    values[field] = ""
        return values


# Scope policies per capability: strict boundaries prevent unauthorized side effects or scope creep
CAPABILITY_SCOPES: Dict[Capability, Dict[str, List[str]]] = {
    Capability.LEAD_DISCOVERY: {
        "authorized": ["search_prospects", "verify_leads", "enrich_contacts"],
        "forbidden": ["draft_outreach", "send_email", "publish_post", "propose_atxp_send"],
    },
    Capability.OUTREACH: {
        "authorized": ["research_target", "formulate_strategy", "draft_outreach", "quality_gate", "propose_atxp_send"],
        "forbidden": ["publish_post", "auto_send_without_approval"],
    },
    Capability.RESEARCH: {
        "authorized": ["web_search", "synthesize_report", "cite_sources"],
        "forbidden": ["draft_outreach", "send_email", "publish_post", "propose_atxp_send"],
    },
    Capability.MARKETING: {
        "authorized": ["draft_content", "apply_brand_voice", "propose_atxp_post"],
        "forbidden": ["send_email", "discover_leads"],
    },
    Capability.SALES: {
        "authorized": ["query_pipeline", "analyze_deals", "suggest_next_step"],
        "forbidden": ["send_email", "publish_post"],
    },
    Capability.FUNDRAISING: {
        "authorized": ["discover_investors", "research_vcs", "outline_pitch"],
        "forbidden": ["send_email", "publish_post"],
    },
    Capability.GENERAL: {
        "authorized": ["direct_answer"],
        "forbidden": ["send_email", "publish_post", "propose_atxp_send"],
    },
}

DELIVERABLE_BY_CAPABILITY: Dict[Capability, str] = {
    Capability.LEAD_DISCOVERY: "lead_list",
    Capability.OUTREACH: "email_outreach",
    Capability.RESEARCH: "research_report",
    Capability.MARKETING: "content_draft",
    Capability.SALES: "pipeline_summary",
    Capability.FUNDRAISING: "research_report",
    Capability.GENERAL: "direct_answer",
}

# Structural action-object patterns (verb + primary object, NOT isolated keywords)
_LEAD_OBJECT_RE = re.compile(
    r"\b(?:find|get|list|show|give\s+me|discover|identify|source|pull|search(?:\s+for)?)\b"
    r".{0,50}?\b(?:leads?|prospects?|founders?|ceos?|ctos?|decision\s+makers?|contacts?)\b",
    re.IGNORECASE,
)
_STARTUP_LIST_RE = re.compile(
    r"\b(?:find|list|show|give\s+me|top\s+\d+)\b.{0,40}?\b(?:startups?|companies|firms|saas|ventures?)\b"
    r"(?!.{0,30}\b(?:competitor|market\s+size|valuation|vs|compare|analysis)\b)",
    re.IGNORECASE,
)
_EXPLICIT_OUTREACH_RE = re.compile(
    r"\b(?:write|draft|compose|send|create|generate)\b.{0,35}?\b(?:cold\s+email|outreach\s+email|sales\s+email|pitch\s+email|email\s+to|follow[\s-]?up|emails?|outreach|dm|message)\b"
    r"|\b(?:outreach\s+to|reach\s+out\s+to|email|mail|pitch|dm|message)\s+(?:the\s+)?(?:founder|ceo|cto|him|her|them|[A-Za-z][a-z]+)"
    r"|\b(?:just\s+send\s+(?:him|her|them)|mail\s+(?:him|her|them)|email\s+(?:him|her|them)|dm\s+(?:him|her|them))\b",
    re.IGNORECASE,
)
_MARKETING_RE = re.compile(
    r"\b(?:write|draft|create|generate|compose|post|publish)\b.{0,30}?\b(?:linkedin\s+post|tweet|thread|newsletter|blog\s+post|article|social\s+post|post\s+about|content)\b",
    re.IGNORECASE,
)
_RESEARCH_RE = re.compile(
    r"\b(?:research|analyze|analyse|compare|study|investigate|deep\s+dive|market\s+analysis|competitor\s+analysis|swot|landscape)\b"
    r"|\b(?:who\s+are\s+the\s+competitors|what\s+is\s+the\s+market|how\s+does\s+.+?\s+compare)\b",
    re.IGNORECASE,
)
_FUNDRAISING_RE = re.compile(
    r"\b(?:find|list|match|research|pitch)\b.{0,35}?\b(?:vcs?|investors?|angels?|venture\s+capital|seed\s+investors?|pitch\s+deck)\b",
    re.IGNORECASE,
)
_CONTEXT_REF_RE = re.compile(
    r"\b(?:them|those|these|him|her|his|their|the\s+first\s+\d+|the\s+above|previous|that\s+list|these\s+leads|those\s+founders|#\d+|it)\b",
    re.IGNORECASE,
)


def _extract_count(text: str) -> Optional[int]:
    m = re.search(r"\b(\d{1,2})\s+(?:leads?|prospects?|founders?|ceos?|startups?|companies|investors?|vcs?|contacts?)\b", text, re.IGNORECASE)
    if m:
        val = int(m.group(1))
        return max(1, min(val, 25))
    m2 = re.search(r"\btop\s+(\d{1,2})\b", text, re.IGNORECASE)
    if m2:
        val = int(m2.group(1))
        return max(1, min(val, 25))
    return None


class IntentPlanner:
    """
    Plans execution from natural language goal + conversation context + CapabilityRegistry.
    """

    @classmethod
    def plan_deterministic(
        cls,
        goal: str,
        conversation_history: Optional[List[Dict[str, Any]]] = None,
        focus_hint: Optional[str] = None,
    ) -> ExecutionPlan:
        """
        Fast, deterministic semantic planner (<1ms).
        Resolves capability, deliverable type, entities, scope boundaries, and clarification needs.
        """
        text = (goal or "").strip()
        lower = text.lower()
        history = conversation_history or []
        references_prior = bool(_CONTEXT_REF_RE.search(lower)) and len(history) > 0

        # 1. Determine capability by structural intent (NOT isolated keyword bags)
        capability = Capability.GENERAL
        confidence = 0.75
        reasoning = "General query or advisory request."

        # Explicit UI focus hint (only when user explicitly chose a non-'all' mode)
        hint_map = {
            "lead_gen": Capability.LEAD_DISCOVERY,
            "outreach": Capability.OUTREACH,
            "marketing": Capability.MARKETING,
            "strategy": Capability.RESEARCH,
        }

        has_explicit_outreach = bool(_EXPLICIT_OUTREACH_RE.search(text))
        has_lead_discovery = bool(_LEAD_OBJECT_RE.search(text)) or bool(_STARTUP_LIST_RE.search(text))
        has_marketing = bool(_MARKETING_RE.search(text))
        has_fundraising = bool(_FUNDRAISING_RE.search(text))
        has_research = bool(_RESEARCH_RE.search(text))

        # Priority: explicit verb+object beats incidental filter words (e.g. "raised funding" inside a lead query)
        if has_marketing and not has_explicit_outreach:
            capability = Capability.MARKETING
            confidence = 0.92
            reasoning = "User explicitly requested marketing content creation."
        elif has_fundraising and not has_explicit_outreach:
            capability = Capability.FUNDRAISING
            confidence = 0.90
            reasoning = "User requested investor/VC discovery or fundraising support."
        elif has_lead_discovery and not has_explicit_outreach:
            capability = Capability.LEAD_DISCOVERY
            confidence = 0.95
            reasoning = "User requested finding/listing leads, founders, or prospects."
        elif has_explicit_outreach:
            capability = Capability.OUTREACH
            confidence = 0.93
            reasoning = "User explicitly requested drafting or sending outreach."
        elif has_research:
            capability = Capability.RESEARCH
            confidence = 0.90
            reasoning = "User requested research, comparison, or market analysis."
        elif focus_hint and focus_hint in hint_map:
            capability = hint_map[focus_hint]
            confidence = 0.80
            reasoning = f"Resolved via explicit user focus mode '{focus_hint}'."

        # 2. Extract and strictly validate entities
        extracted = extract_target_from_goal(text)
        company_name = extracted.get("company_name", "")
        person_name = extracted.get("person_name", "")
        recipient_email = extracted.get("recipient_email", "")
        role = extracted.get("role", "Founder")

        if company_name and not _is_valid_entity_candidate(company_name):
            company_name = ""
        if person_name and not _is_valid_entity_candidate(person_name):
            person_name = ""

        entities = {
            "company_name": company_name,
            "person_name": person_name,
            "role": role,
            "recipient_email": recipient_email,
            "intent_type": extracted.get("intent_type", "sales"),
        }

        # 3. Context resolution for follow-ups (e.g. "draft emails to them")
        if capability == Capability.OUTREACH and not (company_name or person_name or recipient_email):
            if references_prior:
                # Try to resolve entity from last assistant message if available
                for msg in reversed(history[-6:]):
                    content = msg.get("content", "")
                    if msg.get("role") == "assistant" and content:
                        entities["prior_context_excerpt"] = content[:600]
                        break

        # 4. Smart Clarification Gate: ask ONLY when missing info materially blocks execution
        needs_clarification = False
        clarification_question = ""
        if capability == Capability.OUTREACH:
            has_target = bool(company_name or person_name or recipient_email or entities.get("prior_context_excerpt"))
            if not has_target:
                needs_clarification = True
                clarification_question = (
                    "Who would you like me to draft this outreach for? Please share a person's name, "
                    "company, or email address (or ask me to find leads first)."
                )

        # 5. Scope enforcement from CAPABILITY_SCOPES
        scope = CAPABILITY_SCOPES.get(capability, CAPABILITY_SCOPES[Capability.GENERAL])
        deliverable_type = "clarification" if needs_clarification else DELIVERABLE_BY_CAPABILITY.get(capability, "direct_answer")

        return ExecutionPlan(
            capability=capability,
            deliverable_type=deliverable_type,
            confidence=confidence,
            reasoning=reasoning,
            authorized_actions=list(scope["authorized"]),
            forbidden_actions=list(scope["forbidden"]),
            entities=entities,
            count=_extract_count(text),
            criteria=text,
            references_prior_context=references_prior,
            needs_clarification=needs_clarification,
            clarification_question=clarification_question,
        )

    @classmethod
    async def plan_with_llm(
        cls,
        goal: str,
        conversation_history: Optional[List[Dict[str, Any]]] = None,
        focus_hint: Optional[str] = None,
        llm_callable: Optional[Any] = None,
    ) -> ExecutionPlan:
        """
        Hybrid planner: runs deterministic structural plan first; if confidence < 0.88
        and an async llm_callable is provided, refines using the CapabilityRegistry catalog.
        """
        det_plan = cls.plan_deterministic(goal, conversation_history, focus_hint)
        if det_plan.confidence >= 0.88 or llm_callable is None:
            return det_plan

        registry = get_capability_registry()
        cap_summary = [
            {"name": d.name.value, "tasks": d.supported_tasks, "outputs": d.outputs}
            for d in registry.list_all()
        ]
        recent_turns = [
            f"{m.get('role', 'user')}: {str(m.get('content', ''))[:200]}"
            for m in (conversation_history or [])[-4:]
        ]

        prompt = (
            "You are the FounderOS Intent Planner. Classify the user's request into exactly ONE capability "
            "from the registry and extract only explicitly stated entities (NEVER guess or invent entities).\n\n"
            f"CAPABILITIES:\n{json.dumps(cap_summary, indent=2)}\n\n"
            f"RECENT CONTEXT:\n{chr(10).join(recent_turns) or 'None'}\n\n"
            f"USER REQUEST: {goal}\n\n"
            "Return ONLY valid JSON with keys: "
            '{"capability": "<lead_discovery|outreach|research|marketing|sales|fundraising|general>", '
            '"company_name": "", "person_name": "", "needs_clarification": false, "clarification_question": "", "reasoning": ""}'
        )

        try:
            raw = await llm_callable(prompt)
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if not match:
                return det_plan
            parsed = json.loads(match.group(0))
            cap_str = str(parsed.get("capability", "")).lower().strip()
            cap_enum = Capability(cap_str) if cap_str in {c.value for c in Capability} else det_plan.capability

            comp = str(parsed.get("company_name") or "").strip()
            pers = str(parsed.get("person_name") or "").strip()
            if comp and not _is_valid_entity_candidate(comp):
                comp = ""
            if pers and not _is_valid_entity_candidate(pers):
                pers = ""

            scope = CAPABILITY_SCOPES.get(cap_enum, CAPABILITY_SCOPES[Capability.GENERAL])
            needs_clar = bool(parsed.get("needs_clarification", False))
            clar_q = str(parsed.get("clarification_question") or "").strip()

            if cap_enum == Capability.OUTREACH and not (comp or pers or det_plan.entities.get("recipient_email") or det_plan.entities.get("prior_context_excerpt")):
                needs_clar = True
                if not clar_q:
                    clar_q = det_plan.clarification_question or "Who would you like me to draft this outreach for?"

            return ExecutionPlan(
                capability=cap_enum,
                deliverable_type="clarification" if needs_clar else DELIVERABLE_BY_CAPABILITY.get(cap_enum, "direct_answer"),
                confidence=0.9,
                reasoning=str(parsed.get("reasoning") or det_plan.reasoning),
                authorized_actions=list(scope["authorized"]),
                forbidden_actions=list(scope["forbidden"]),
                entities={
                    **det_plan.entities,
                    "company_name": comp or det_plan.entities.get("company_name", ""),
                    "person_name": pers or det_plan.entities.get("person_name", ""),
                },
                count=det_plan.count,
                criteria=det_plan.criteria,
                references_prior_context=det_plan.references_prior_context,
                needs_clarification=needs_clar,
                clarification_question=clar_q,
            )
        except Exception as exc:
            logger.warning(f"LLM intent refinement failed, using deterministic plan: {exc}")
            return det_plan
