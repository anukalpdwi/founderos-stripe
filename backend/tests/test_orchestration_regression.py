"""
Regression Evaluation Harness for FounderOS-AI Orchestration Architecture.

Tests end-to-end:
1. Intent understanding across diverse, unseen requests (lead discovery, research, outreach, marketing, general).
2. Scope enforcement (lead discovery must NEVER authorize outreach drafting or email sending).
3. Entity resolution (no misidentifying common verbs/modifiers like "Find" as company/person names).
4. Context awareness (resolving follow-ups like "draft emails to them" from conversation history).
5. Smart clarification (asks when target is missing for outreach; acts immediately for valid lead queries).
6. Quality gate & approval enforcement (rejected drafts & non-email deliverables are blocked at API level).
7. Jarvis IntentClassifier alignment.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.goal_parser import extract_target_from_goal
from app.core.intent_planner import IntentPlanner
from app.core.task_context import Capability
from app.core.task_manager import task_manager
from app.agents.jarvis import IntentClassifier, JarvisIntent


# ---------------------------------------------------------------------------
# 1. Lead Discovery Across Industries (Never Misrouted to Outreach/Research)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prompt", [
    "Find leads of 3 founders, who are building in Healthtech and raised 1st round funding.",
    "Get me 5 fintech founders in London who recently raised seed funding",
    "List 10 B2B SaaS prospects in Austin with decision maker emails",
    "Discover 4 climate tech startups in Europe and their founders",
    "Show me 5 AI infrastructure startups in SF",
])
def test_lead_discovery_intent_and_scope(prompt: str):
    plan = IntentPlanner.plan_deterministic(prompt)
    assert plan.capability == Capability.LEAD_DISCOVERY
    assert plan.deliverable_type == "lead_list"
    assert plan.needs_clarification is False
    assert "draft_outreach" in plan.forbidden_actions
    assert "send_email" in plan.forbidden_actions
    assert "propose_atxp_send" in plan.forbidden_actions
    # Must never misidentify "Find", "Get", "List", etc. as a company or person
    assert plan.entities.get("company_name", "").lower() not in {"find", "get", "list", "discover", "show"}
    assert plan.entities.get("person_name", "").lower() not in {"find founder", "get founder", "list founder"}


# ---------------------------------------------------------------------------
# 2. Research, Analysis, Marketing, and General Questions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prompt,expected_cap,expected_deliv", [
    ("Analyze the competitive landscape for AI coding assistants in 2026", Capability.RESEARCH, "research_report"),
    ("Compare Linear vs Jira for early-stage engineering teams", Capability.RESEARCH, "research_report"),
    ("Draft a LinkedIn post about why founder-led sales wins early on", Capability.MARKETING, "content_draft"),
    ("What is a good burn multiple for a seed-stage SaaS startup?", Capability.GENERAL, "direct_answer"),
])
def test_research_marketing_general_routing(prompt: str, expected_cap: Capability, expected_deliv: str):
    plan = IntentPlanner.plan_deterministic(prompt)
    assert plan.capability == expected_cap
    assert plan.deliverable_type == expected_deliv
    assert "send_email" in plan.forbidden_actions


# ---------------------------------------------------------------------------
# 3. Outreach Generation & Entity Resolution
# ---------------------------------------------------------------------------

def test_outreach_with_explicit_target():
    plan = IntentPlanner.plan_deterministic("Write a cold email to Vivek at Sarvam AI about voice AI")
    assert plan.capability == Capability.OUTREACH
    assert plan.deliverable_type == "email_outreach"
    assert plan.needs_clarification is False
    assert "Sarvam" in plan.entities.get("company_name", "")
    assert "Vivek" in plan.entities.get("person_name", "")


def test_goal_parser_never_guesses_find_as_entity():
    target = extract_target_from_goal(
        "Find leads of 3 founders, who are building in Healthtech and raised 1st round funding."
    )
    assert target["company_name"] == ""
    assert target["person_name"] == ""


# ---------------------------------------------------------------------------
# 4. Contextual Follow-Ups & Smart Clarification
# ---------------------------------------------------------------------------

def test_outreach_without_target_or_context_requests_clarification():
    plan = IntentPlanner.plan_deterministic("Write a cold email")
    assert plan.capability == Capability.OUTREACH
    assert plan.needs_clarification is True
    assert plan.deliverable_type == "clarification"
    assert len(plan.clarification_question) > 10


def test_outreach_followup_with_prior_context_resolves():
    history = [
        {"role": "user", "content": "Find 3 healthtech founders"},
        {"role": "assistant", "content": "1. Dr. Jane Doe (MedSync AI) - jane@medsync.ai\n2. Alex Kim (CareFlow)"},
    ]
    plan = IntentPlanner.plan_deterministic("Draft cold emails to the first 2", conversation_history=history)
    assert plan.capability == Capability.OUTREACH
    assert plan.references_prior_context is True
    assert plan.needs_clarification is False


# ---------------------------------------------------------------------------
# 5. Jarvis IntentClassifier Alignment
# ---------------------------------------------------------------------------

def test_jarvis_classifier_routes_healthtech_lead_query_to_sales_task():
    classifier = IntentClassifier()
    res = classifier.classify(
        "Find leads of 3 founders, who are building in Healthtech and raised 1st round funding."
    )
    assert res["intent"] == JarvisIntent.SALES_TASK


def test_jarvis_classifier_routes_outreach_to_outreach_email():
    classifier = IntentClassifier()
    res = classifier.classify("Write a cold email to Satya Nadella at Microsoft")
    assert res["intent"] == JarvisIntent.OUTREACH_EMAIL


# ---------------------------------------------------------------------------
# 6. Quality Gate & Deliverable Type Enforcement at Approval Endpoint
# ---------------------------------------------------------------------------

def test_approve_blocks_quality_rejected_task():
    from main import app
    client = TestClient(app)

    task = task_manager.create_task(
        user_id="test_user_qg",
        goal="Write cold email to Acme",
        task_type="outreach",
    )
    task_manager.complete_task(
        task_id=task["id"],
        deliverable={
            "type": "email_outreach",
            "quality_blocked": True,
            "critique": {"verdict": "rejected", "overall_score": 4.0},
            "email_draft": {"subject": "Hi", "body": "Hi [First Name]"},
        },
        is_degraded=True,
        requires_approval=True,
    )

    resp = client.post(
        f"/api/v1/tasks/{task['id']}/approve",
        json={"user_id": "test_user_qg"},
    )
    assert resp.status_code == 422
    assert "Quality Gate" in resp.json()["detail"]


def test_approve_blocks_non_outreach_deliverable():
    from main import app
    client = TestClient(app)

    task = task_manager.create_task(
        user_id="test_user_lead",
        goal="Find 3 healthtech founders",
        task_type="lead_discovery",
    )
    task_manager.complete_task(
        task_id=task["id"],
        deliverable={
            "type": "lead_list",
            "leads": [{"person_name": "Jane Doe", "company_name": "MedSync"}],
        },
        is_degraded=False,
        requires_approval=True,
    )

    resp = client.post(
        f"/api/v1/tasks/{task['id']}/approve",
        json={"user_id": "test_user_lead"},
    )
    assert resp.status_code == 422
    assert "lead_list" in resp.json()["detail"]
