"""
Phase 2 Test Suite: Intelligent Contact Discovery & Provenance Engine

Tests:
1. Successful contact discovery from research evidence / official domain with provenance.
2. Missing contacts: graceful halt, research & draft preserved, blocked state maintained.
3. Invalid / restricted domains rejected (linkedin.com, techcrunch.com, disposable, etc.).
4. Accurate verification status distinction (verified vs mx_confirmed vs not_found).
5. Provider failure resilience and bounded recovery without crashing.
6. Honest provenance tracking (method, source_url, status, confidence).
7. Task resumption: unblocking deliverable, updating ATXP, and avoiding repeated loops.
"""

import pytest
import asyncio
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from app.db.database import init_db
from app.core.task_manager import (
    PersistentTaskManager,
    TaskStatus,
    task_manager,
)
from app.agents.protocols import ATXPLedger, ATXPTransaction
from app.intelligence.contact_discovery import (
    ContactDiscoveryEngine,
    ContactDiscoveryResult,
    VerificationStatus,
    DiscoveryMethod,
)
from app.intelligence.outreach_validator import OutreachValidationGate
from main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


# ============================================================================
# 1. Direct Engine Unit Tests: Discovery & Provenance
# ============================================================================

@pytest.mark.asyncio
async def test_contact_discovery_from_research_corpus():
    """Strategy 1: Discovers verified contact directly from existing research evidence."""
    research_data = {
        "company_summary": "Emergent builds multi-agent workflows. For inquiries contact team@emergent.ai.",
        "sources_used": ["https://emergent.ai/about"],
        "evidence": [
            {
                "title": "Emergent Team",
                "excerpt": "Mukund can be reached directly at mukund@emergent.ai for technical partnerships.",
                "source_url": "https://emergent.ai/team",
            }
        ]
    }

    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(True, False)):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Mukund",
            company_name="Emergent",
            role="Founder",
            research_data=research_data,
        )

    assert res.discovered_email == "mukund@emergent.ai"
    assert res.discovery_method == DiscoveryMethod.RESEARCH_EXTRACTION
    assert res.verification_status == VerificationStatus.VERIFIED
    assert res.confidence_score >= 0.8
    assert res.is_usable is True
    assert "emergent.ai" in res.official_domain
    assert len(res.attempts) >= 1


@pytest.mark.asyncio
async def test_contact_discovery_missing_halts_honestly():
    """When no contact is discoverable, engine reports not_found without fabricating."""
    research_data = {
        "company_summary": "Stealth AI startup building private models.",
        "sources_used": ["https://news.ycombinator.com/item?id=999"],
        "evidence": []
    }

    # Simulate no MX records and no public pages
    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(False, False)), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", return_value=None):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Jane Doe",
            company_name="StealthCo",
            role="Founder",
            research_data=research_data,
        )

    assert res.discovered_email == ""
    assert res.discovery_method == DiscoveryMethod.NOT_FOUND
    assert res.verification_status == VerificationStatus.NOT_FOUND
    assert res.confidence_score == 0.0
    assert res.is_usable is False
    assert len(res.attempts) >= 1


@pytest.mark.asyncio
async def test_contact_discovery_mx_confirmed_distinction():
    """Distinguishes mx_confirmed pattern heuristic from verified status."""
    research_data = {
        "company_summary": "Sarvam AI is building foundational models for India.",
        "sources_used": ["https://sarvam.ai"],
        "evidence": []
    }

    # Domain exists with active MX records, but no public email was written in the text
    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(True, False)), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", return_value="sarvam.ai"):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Vivek Raghavan",
            company_name="Sarvam AI",
            role="Co-founder",
            research_data=research_data,
        )

    assert res.discovered_email == "vivek@sarvam.ai"
    assert res.discovery_method == DiscoveryMethod.MX_PATTERN_HEURISTIC
    # MUST be mx_confirmed, NEVER falsely claimed as verified!
    assert res.verification_status == VerificationStatus.MX_CONFIRMED
    assert res.verification_status != VerificationStatus.VERIFIED
    assert res.is_usable is True
    assert res.mx_records_found is True
    assert res.confidence_score < 0.8  # Lower confidence than direct extraction


@pytest.mark.asyncio
async def test_contact_discovery_rejects_blacklisted_and_news_domains():
    """Never extracts emails from social platforms or news sites as the founder's email."""
    research_data = {
        "company_summary": "Article on TechCrunch about founder.",
        "sources_used": ["https://techcrunch.com/2026/05/article"],
        "evidence": [
            {
                "title": "TechCrunch Reporter",
                "excerpt": "Tips can be sent to reporter@techcrunch.com or contact@linkedin.com",
                "source_url": "https://techcrunch.com",
            }
        ]
    }

    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(False, False)), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", return_value=None):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Alex Smith",
            company_name="Novelty AI",
            role="Founder",
            research_data=research_data,
        )

    # Must NOT select reporter@techcrunch.com or contact@linkedin.com
    assert res.discovered_email != "reporter@techcrunch.com"
    assert res.discovered_email != "contact@linkedin.com"
    assert res.discovered_email == ""
    assert res.is_usable is False


@pytest.mark.asyncio
async def test_contact_discovery_provider_failure_resilience():
    """Engine catches provider/network exceptions without crashing."""
    research_data = {"sources_used": ["https://example.com"]}

    # Simulate DNS and HTTP throwing exceptions
    with patch.object(ContactDiscoveryEngine, "check_mx_records", side_effect=Exception("DNS server timeout")), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", side_effect=Exception("Tavily 503")):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Mukund",
            company_name="Emergent",
            research_data=research_data,
        )

    # Must fail gracefully
    assert res.discovered_email == ""
    assert res.verification_status == VerificationStatus.NOT_FOUND
    assert res.is_usable is False


# ============================================================================
# 2. Workflow & Task Resumption Integration Tests
# ============================================================================

def test_task_endpoint_discover_contact_unblocks_when_found():
    """Calling POST /{id}/discover-contact unblocks task when valid contact found."""
    user_id = "founder_disc_1"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="DeepOutreachWriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Compute scaling", "body": "Hi Mukund..."},
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_disc_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    # Initially blocked deliverable with missing recipient
    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": ""},
        "email_draft": {"subject": "Compute scaling", "body": "Hi Mukund..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "atxp_transaction_id": p_txn.id,
        "prospect_research": {
            "company_summary": "Emergent AI platform.",
            "sources_used": ["https://emergent.ai"],
            "evidence": [
                {"title": "Team", "excerpt": "Contact Mukund at mukund@emergent.ai", "source_url": "https://emergent.ai/team"}
            ]
        }
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Verify task is currently blocked
    t_before = task_manager.get_task(task_id)
    assert t_before["deliverable"]["is_blocked"] is True

    # Call POST /api/v1/tasks/{task_id}/discover-contact
    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(True, False)):
        resp = client.post(f"/api/v1/tasks/{task_id}/discover-contact")

    assert resp.status_code == 200
    data = resp.json()
    deliv = data["deliverable"]

    # Must now be unblocked!
    assert deliv["is_blocked"] is False
    assert deliv["blocker"] is None
    assert deliv["recipient_email"] == "mukund@emergent.ai"
    assert deliv["target"]["recipient_email"] == "mukund@emergent.ai"
    assert deliv["contact_discovery"]["verification_status"] == VerificationStatus.VERIFIED

    # Linked ATXP transaction must be synchronized
    t = ATXPLedger.get_transaction(p_txn.id)
    assert t["payload"]["to"] == "mukund@emergent.ai"


def test_task_endpoint_discover_contact_preserves_block_when_not_found():
    """Calling discover-contact when no address exists preserves blocked state and research."""
    user_id = "founder_disc_2"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Stealth founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="DeepOutreachWriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Intro", "body": "Hi Jane..."},
        requires_approval=True,
        description="Draft send",
        correlation_id=task_id,
        idempotency_key=f"tx_disc_fail_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "UnknownStealth", "person": "Jane", "recipient_email": ""},
        "email_draft": {"subject": "Intro", "body": "Hi Jane..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "atxp_transaction_id": p_txn.id,
        "prospect_research": {"company_summary": "Stealth company", "sources_used": []}
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(False, False)), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", return_value=None):
        resp = client.post(f"/api/v1/tasks/{task_id}/discover-contact")

    assert resp.status_code == 200
    data = resp.json()
    deliv = data["deliverable"]

    # Must remain blocked
    assert deliv["is_blocked"] is True
    assert deliv["blocker"] == "missing_recipient"
    assert deliv["recipient_email"] == ""
    assert deliv["contact_discovery"]["verification_status"] == VerificationStatus.NOT_FOUND

    # Draft must be fully preserved
    assert deliv["email_draft"]["subject"] == "Intro"


def test_task_endpoint_prevents_duplicate_discovery_loop():
    """If deliverable already has a verified recipient and is not blocked, does not re-query."""
    user_id = "founder_disc_3"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": "mukund@emergent.ai"},
        "email_draft": {"subject": "Scale", "body": "Hi Mukund..."},
        "recipient_email": "mukund@emergent.ai",
        "is_blocked": False,
        "contact_discovery": {
            "discovered_email": "mukund@emergent.ai",
            "verification_status": "verified"
        }
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    with patch.object(ContactDiscoveryEngine, "discover_contact") as mock_disc:
        resp = client.post(f"/api/v1/tasks/{task_id}/discover-contact")
        assert resp.status_code == 200
        # Engine should NOT have been called again!
        mock_disc.assert_not_called()


def test_manually_supplied_email_provenance_and_unverified_status():
    """Manual email input is recorded as manually_supplied, NOT verified, with approval required."""
    user_id = "founder_safety_1"
    task = task_manager.create_task(
        user_id=user_id,
        goal="Contact Emergent founder",
        task_type="deep_research_and_outreach",
    )
    task_id = task["id"]

    txn = ATXPTransaction(
        user_id=user_id,
        agent="DeepOutreachWriterAgent",
        type="email_send",
        payload={"to": "", "subject": "Intro", "body": "Hi Mukund..."},
        requires_approval=True,
        description="Awaiting Recipient Address",
        correlation_id=task_id,
        idempotency_key=f"tx_manual_{task_id}",
    )
    p_txn = ATXPLedger.propose(txn)

    deliverable = {
        "type": "email_outreach",
        "target": {"company": "Emergent", "person": "Mukund", "recipient_email": ""},
        "email_draft": {"subject": "Intro", "body": "Hi Mukund..."},
        "recipient_email": "",
        "is_blocked": True,
        "blocker": "missing_recipient",
        "atxp_transaction_id": p_txn.id,
    }
    task_manager.complete_task(task_id, deliverable=deliverable, requires_approval=True)

    # Founder manually supplies recipient email
    edit_resp = client.patch(
        f"/api/v1/tasks/{task_id}/deliverable",
        json={
            "recipient_email": "mukund@emergent.ai",
            "subject": "Emergent orchestration",
            "body": "Hi Mukund, congratulations on the round and product launch...",
        }
    )
    assert edit_resp.status_code == 200
    deliv = edit_resp.json()["deliverable"]

    # 1. Verification status MUST be manually_supplied, NEVER verified!
    assert deliv["contact_discovery"]["verification_status"] == VerificationStatus.MANUALLY_SUPPLIED
    assert deliv["contact_discovery"]["verification_status"] != VerificationStatus.VERIFIED
    assert deliv["contact_discovery"]["discovery_method"] == DiscoveryMethod.MANUAL_INPUT
    assert deliv["contact_discovery"]["source_url"] == "user_provided"

    # 2. Synchronized ATXP transaction must require review and approval
    updated_txn = ATXPLedger.get_transaction(p_txn.id)
    assert updated_txn["payload"]["to"] == "mukund@emergent.ai"
    assert updated_txn["requires_approval"] is True
    assert "review required" in updated_txn["description"].lower()


@pytest.mark.asyncio
async def test_mx_pattern_discovery_cannot_bypass_approval_and_remains_mx_confirmed():
    """MX pattern heuristics strictly remain mx_confirmed and cannot bypass approval gates."""
    research_data = {
        "company_summary": "Emergent AI platform.",
        "sources_used": ["https://emergent.ai"],
        "evidence": []
    }

    # Discover contact via MX pattern heuristic
    with patch.object(ContactDiscoveryEngine, "check_mx_records", return_value=(True, False)), \
         patch.object(ContactDiscoveryEngine, "resolve_official_domain", return_value="emergent.ai"):
        res = await ContactDiscoveryEngine.discover_contact(
            person_name="Mukund",
            company_name="Emergent",
            role="Founder",
            research_data=research_data,
        )

    # 1. Must be mx_confirmed, strictly NOT verified
    assert res.verification_status == VerificationStatus.MX_CONFIRMED
    assert res.verification_status != VerificationStatus.VERIFIED
    assert res.discovery_method == DiscoveryMethod.MX_PATTERN_HEURISTIC
    assert "review required" in res.details.lower()

    # 2. Gate check: without explicit user authorization, send validation must fail!
    gate_res = OutreachValidationGate.validate_send_readiness(
        recipient_email=res.discovered_email,
        subject="Emergent orchestration insights",
        body="Hi Mukund, saw Emergent's round and loved the architecture...",
        target_person="Mukund",
        target_company="Emergent",
        is_approved_by_user=False,  # Attempting to bypass approval
    )
    assert gate_res.is_valid is False
    assert any("approval is required" in e.lower() for e in gate_res.errors)

