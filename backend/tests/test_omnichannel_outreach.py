"""
End-to-end verification tests for Omnichannel Contact Discovery,
Adaptive Channel Decisioning, Version History, and HITL Approval.
"""

import pytest
from fastapi.testclient import TestClient

from app.intelligence.contact_discovery import ContactDiscoveryEngine, VerificationStatus
from app.core.task_manager import task_manager


@pytest.mark.asyncio
async def test_omnichannel_discovers_linkedin_and_x_when_email_missing():
    research_data = {
        "company_summary": "Abridge is an AI clinical documentation platform.",
        "sources_used": [
            "https://www.linkedin.com/in/shivdevrao",
            "https://x.com/ShivdevRao",
        ],
    }
    res = await ContactDiscoveryEngine.discover_omnichannel(
        person_name="Shiv Rao",
        company_name="",  # No domain -> email will not be fabricated
        research_data=research_data,
    )
    assert res.is_usable is False
    assert res.discovered_email == ""
    assert res.channels["linkedin"]["available"] is True
    assert res.channels["linkedin"]["value"] == "https://www.linkedin.com/in/shivdevrao"
    assert res.channels["x"]["available"] is True
    assert res.recommended_channel == "linkedin"
    assert "email" in res.unavailable_reasons


@pytest.mark.asyncio
async def test_omnichannel_prefers_verified_explicit_email():
    res = await ContactDiscoveryEngine.discover_omnichannel(
        person_name="Shiv Rao",
        company_name="Abridge",
        explicit_email="shiv.rao@abridge.com",
    )
    assert res.is_usable is True
    assert res.discovered_email == "shiv.rao@abridge.com"
    assert res.recommended_channel == "email"
    assert res.verification_status == VerificationStatus.MANUALLY_SUPPLIED


@pytest.mark.asyncio
async def test_omnichannel_reports_none_when_no_channels_exist():
    res = await ContactDiscoveryEngine.discover_omnichannel(
        person_name="Unknown Person",
        company_name="",
        research_data={"sources_used": []},
    )
    assert res.recommended_channel == "none"
    assert res.channels["email"]["available"] is False


@pytest.mark.asyncio
async def test_omnichannel_rejects_unrelated_email_and_social_urls():
    research_data = {
        "company_summary": "Naval Ravikant is an angel investor. Contact hi@pinterest.com for media.",
        "sources_used": [
            "https://x.com/home",
            "https://x.com/randomperson123",
            "https://x.com/naval",
        ],
    }
    res = await ContactDiscoveryEngine.discover_omnichannel(
        person_name="Naval Ravikant",
        company_name="Naval Ravikant",
        research_data=research_data,
    )
    assert res.discovered_email != "hi@pinterest.com"
    assert res.channels["email"]["available"] is False
    assert res.channels["x"]["available"] is True
    assert res.channels["x"]["value"] == "https://x.com/naval"
    assert res.recommended_channel == "x"


def test_edit_deliverable_appends_version_history_and_revalidates():
    from main import app
    client = TestClient(app)

    task = task_manager.create_task(
        user_id="test_hitl_user",
        goal="Outreach to Shiv Rao at Abridge",
        task_type="outreach",
    )
    task_manager.complete_task(
        task_id=task["id"],
        deliverable={
            "type": "email_outreach",
            "channel": "email",
            "target": {"person": "Shiv Rao", "company": "Abridge", "recipient_email": ""},
            "email_draft": {"subject": "Quick note", "body": "Hi [First Name], saw Abridge."},
            "prospect_research": {
                "company_summary": "Abridge builds AI clinical documentation.",
                "sources_used": ["https://abridge.com"],
            },
            "version_history": [
                {"version": 1, "channel": "email", "subject": "Quick note", "body": "Hi [First Name], saw Abridge.", "source": "initial_generation"}
            ],
            "quality_blocked": True,
            "is_blocked": True,
            "blocker": "quality_gate_rejected",
        },
        is_degraded=True,
        requires_approval=True,
    )

    resp = client.patch(
        f"/api/v1/tasks/{task['id']}/deliverable",
        json={
            "subject": "Abridge + clinical AI workflow",
            "body": "Hi Shiv, congrats on Abridge's clinical documentation momentum. Would love to share how FounderOS-AI automates GTM and ops for teams scaling fast. Open to a quick 10-min chat this week?",
            "recipient_email": "shiv@abridge.com",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    deliv = data["deliverable"]
    assert len(deliv["version_history"]) == 2
    assert deliv["version_history"][1]["source"] == "user_edit"
    assert deliv["recipient_email"] == "shiv@abridge.com"
    assert deliv["is_blocked"] is False


def test_approve_social_channel_ready_for_dispatch():
    from main import app
    from app.agents.protocols import ATXPLedger, ATXPTransaction
    client = TestClient(app)

    task = task_manager.create_task(
        user_id="test_social_user",
        goal="Outreach to Shiv Rao at Abridge",
        task_type="outreach",
    )
    txn = ATXPLedger.propose(ATXPTransaction(
        user_id="test_social_user",
        agent="DeepOutreachWriterAgent",
        type="social_outreach",
        payload={"channel": "linkedin", "target_url": "https://www.linkedin.com/in/shivdevrao", "subject": "LinkedIn", "body": "Hi Shiv, loved Abridge's recent launch!"},
        requires_approval=True,
        description="Send LinkedIn outreach to Shiv Rao",
        correlation_id=task["id"],
        idempotency_key=f"atxp_{task['id']}_send",
    ))
    task_manager.complete_task(
        task_id=task["id"],
        deliverable={
            "type": "email_outreach",
            "channel": "linkedin",
            "channels": {"linkedin": {"available": True, "value": "https://www.linkedin.com/in/shivdevrao"}},
            "target": {"person": "Shiv Rao", "company": "Abridge", "recipient_email": ""},
            "email_draft": {"subject": "LinkedIn", "body": "Hi Shiv, loved Abridge's recent launch!"},
            "channel_draft": {"channel": "linkedin", "body": "Hi Shiv, loved Abridge's recent launch!", "target_url": "https://www.linkedin.com/in/shivdevrao"},
            "atxp_transaction_id": txn.id,
            "is_blocked": False,
            "quality_blocked": False,
        },
        is_degraded=False,
        requires_approval=True,
    )

    resp = client.post(
        f"/api/v1/tasks/{task['id']}/approve",
        json={"user_id": "test_social_user"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["execution_result"]["channel"] == "linkedin"
    assert body["execution_result"]["target_url"] == "https://www.linkedin.com/in/shivdevrao"


@pytest.mark.asyncio
async def test_instinct_style_3turn_naval_outreach_flow():
    """
    End-to-end simulation of the 3-turn Instinct conversation:
    1) Detailed pitch with empty Company Brain -> asks 4-5 grounding questions + checks X route.
    2) Pivot to personal Almanack/India message -> drops pitch, writes exact X message.
    3) 'mail him' -> honest audit of published emails + X/Substack recommendation.
    """
    from unittest.mock import AsyncMock, patch
    from app.agents.jarvis import JarvisOrchestrator
    from app.intelligence.contact_discovery import ContactDiscoveryResult, ChannelInfo

    j = JarvisOrchestrator()
    j.gemini_model = None
    j.groq_client = None
    j.anthropic_client = None

    fake_omni = ContactDiscoveryResult(
        discovered_email="",
        target_person="Naval Ravikant",
        target_company="",
        is_usable=False,
        recommended_channel="x",
        channels={
            "email": {"channel": "email", "available": False, "reason": "No verified personal email."},
            "x": {"channel": "x", "available": True, "value": "https://x.com/naval", "handle": "@naval"},
            "substack": {"channel": "substack", "available": True, "value": "https://nav.al"},
        },
        email_candidates=[
            {"email": "chief@nav.al", "category": "hiring_inbox", "note": "hiring/application inbox, not a general pitch address", "source_url": "https://nav.al"},
            {"email": "naval@ravikant.com", "category": "legacy_inbox", "note": "older/legacy published address; unlikely to reach directly", "source_url": "https://nav.al"},
        ],
    )

    conv_id = None
    with patch("app.intelligence.contact_discovery.ContactDiscoveryEngine.discover_omnichannel", new=AsyncMock(return_value=fake_omni)):
        # Turn 1: Pitch request with sparse Company Brain
        res1 = await j.process_message(
            user_id="instinct_test_user",
            message="Outreach to Naval ravikant, and ask them to invest on FounderOS-AI. Give Detailed brief of FounderOS-AI.",
        )
        conv_id = res1["conversation_id"]
        assert "Send me these:" in res1["response"]
        assert "@naval" in res1["response"]
        assert "LinkedIn" not in res1["response"]

        # Turn 2: Pivot to personal note
        with patch.object(j, "_call_ai", new=AsyncMock(return_value='{"subject": "Note", "body": "Hi Naval, your work and The Almanack of Naval Ravikant have motivated me a lot. Are you planning to come to India anytime soon?"}')):
            res2 = await j.process_message(
                user_id="instinct_test_user",
                message="ok leave it Just send him that He Motivates me a lot, I've read his The Almanack of Naval Ravikant and it is so good. Ask him when is he coming to India",
                conversation_id=conv_id,
            )
        assert "Almanack of Naval Ravikant" in res2["response"]
        assert "India" in res2["response"]
        assert "@naval" in res2["response"]
        assert any(a["action"] == "copy_message" for a in res2["metadata"].get("suggested_actions", []))

        # Turn 3: 'mail him' -> honest email audit
        res3 = await j.process_message(
            user_id="instinct_test_user",
            message="mail him",
            conversation_id=conv_id,
        )
        assert "chief@nav.al" in res3["response"]
        assert "hiring/application inbox" in res3["response"]
        assert "@naval" in res3["response"]
        assert "Which route do you want" in res3["response"]


@pytest.mark.asyncio
async def test_send_it_executes_email_and_never_touches_linkedin():
    """
    Regression test for: user supplies an email in conversation and says 'Send it' / 'Send it on mail'.
    Even if _outreach_contexts or _market_research metadata exist, _handle_execute_action must ONLY
    execute send_email and NEVER fall back to _execute_linkedin_post.
    """
    from unittest.mock import AsyncMock, patch
    from app.agents.jarvis import JarvisOrchestrator
    from app.intelligence.contact_discovery import ContactDiscoveryResult

    j = JarvisOrchestrator()
    j.gemini_model = None
    j.groq_client = None
    j.anthropic_client = None

    fake_omni = ContactDiscoveryResult(
        discovered_email="learnwithanukalp@gmail.com",
        target_person="Nikhil Kamath",
        target_company="Zerodha",
        is_usable=True,
        recommended_channel="email",
        channels={"email": {"channel": "email", "available": True, "value": "learnwithanukalp@gmail.com"}},
    )

    with patch("app.intelligence.contact_discovery.ContactDiscoveryEngine.discover_omnichannel", new=AsyncMock(return_value=fake_omni)), \
         patch.object(j, "_call_ai", new=AsyncMock(return_value='{"subject": "FounderOS-AI x Zerodha", "body": "Hi Nikhil, sharing a quick note on FounderOS-AI."}')):
        res1 = await j.process_message(
            user_id="test_send_user",
            message="ok, send the same message to this email: learnwithanukalp@gmail.com",
        )
    conv_id = res1["conversation_id"]
    # Simulate co-existing metadata keys that previously triggered LinkedIn publish
    j._pending_actions[f"{conv_id}_market_research"] = {"action": "market_research_handoff", "query": "test"}

    with patch.object(j, "_execute_linkedin_post", new=AsyncMock(side_effect=AssertionError("Must NOT call LinkedIn!"))):
        res2 = await j.process_message(
            user_id="test_send_user",
            message="Send it on mail",
            conversation_id=conv_id,
        )
    assert "Sent email to `learnwithanukalp@gmail.com`" in res2["response"]
    assert "LinkedIn" not in res2["response"]


@pytest.mark.asyncio
async def test_linkedin_post_uses_connected_oauth_account():
    """
    Verify _execute_linkedin_post uses the user's connected OAuth account in connected_accounts
    via LinkedInPublisher.post_text instead of failing on expired LINKEDIN_LI_AT cookies.
    """
    from unittest.mock import AsyncMock, patch
    from app.agents.jarvis import JarvisOrchestrator
    from app.db.database import get_db_connection
    from app.services.content_publisher import PostResult

    user_id = "test_li_oauth_user"
    conn = get_db_connection()
    conn.execute("DELETE FROM connected_accounts WHERE user_id = ?", (user_id,))
    conn.execute(
        """
        INSERT INTO connected_accounts
        (id, user_id, platform, access_token, page_id, account_name, is_active, created_at, updated_at)
        VALUES ('acc_li_test', ?, 'linkedin', 'oauth_tok_123', 'urn:li:person:abc123', 'Anukalp Test', 1, datetime('now'), datetime('now'))
        """,
        (user_id,),
    )
    conn.commit()
    conn.close()

    j = JarvisOrchestrator()
    j._pending_actions["conv_li_1"] = {"action": "publish", "platform": "linkedin", "content": "AI Evals explained simply."}

    mock_post = AsyncMock(return_value=PostResult(
        success=True,
        platform="linkedin",
        post_id="urn:li:share:999",
        url="https://www.linkedin.com/feed/update/urn:li:share:999",
    ))

    with patch("app.services.content_publisher.LinkedInPublisher.post_text", new=mock_post):
        resp, agent_used, meta = await j._execute_linkedin_post(user_id, "AI Evals explained simply.", "conv_li_1")

    mock_post.assert_awaited_once()
    assert meta["action"] == "published"
    assert meta["method"] == "oauth_api"
    assert "Anukalp Test" in resp
    assert "https://www.linkedin.com/feed/update/urn:li:share:999" in resp
