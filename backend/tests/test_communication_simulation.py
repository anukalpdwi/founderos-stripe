import pytest
from unittest.mock import AsyncMock, patch

from app.core.jarvis_kernel import JarvisKernel
from app.core.task_context import TaskContext, Capability
from app.capabilities.communication_engine import CommunicationEngine
from app.agents.outreach_writer_agent import EmailDraft
from app.agents.critic_agent import CritiqueResult, CritiqueIssue

@pytest.fixture
def mock_writer():
    with patch("app.capabilities.communication_engine.OutreachWriterAgent") as MockWriter:
        instance = MockWriter.return_value
        # Default mock output
        instance.write_email = AsyncMock(return_value=EmailDraft(
            subject="Test Subject",
            body="Test Body delve",
            cta="Let's talk",
            tone="professional"
        ))
        yield instance

@pytest.fixture
def mock_critic():
    with patch("app.capabilities.communication_engine.CriticAgent") as MockCritic:
        instance = MockCritic.return_value
        
        # We will mock the evaluate method to fail on first try, then pass.
        # This tests the fix loop.
        async def evaluate_side_effect(prospect_research, email_subject, email_body, requested_tone, **kwargs):
            if "delve" in email_body.lower():
                return CritiqueResult(
                    verdict="fail",
                    hallucination_score=0.1,
                    issues=[CritiqueIssue(type="tone", detail="Used AI word 'delve'", severity="medium")],
                    feedback="Remove the word 'delve'"
                )
            else:
                return CritiqueResult(
                    verdict="pass",
                    hallucination_score=0.0,
                    issues=[],
                    feedback="Looks good"
                )
                
        instance.evaluate = AsyncMock(side_effect=evaluate_side_effect)
        yield instance

@pytest.mark.asyncio
async def test_communication_engine_pipeline(mock_writer, mock_critic):
    """
    Tests that the Communication Engine correctly coordinates:
    1. Writer generating a draft
    2. Critic failing it (triggers fix loop)
    3. Writer regenerating
    4. Critic passing it
    5. Humanizer removing AI words
    """
    engine = CommunicationEngine()
    context = TaskContext(
        user_id="founder_123",
        capability=Capability.OUTREACH
    )
    context.kwargs = {"prospect_research": {"name": "Test"}}
    
    # Override writer side effect to fix the issue on the second call
    mock_writer.write_email.side_effect = [
        EmailDraft(subject="Test", body="Let's delve into this", cta="Call me"),
        EmailDraft(subject="Test", body="Let's look into this", cta="Call me")
    ]
    
    result = await engine.execute(context)
    
    # Writer should be called twice (initial + 1 fix)
    assert mock_writer.write_email.call_count == 2
    
    # Critic should be called twice (initial + 1 re-evaluation)
    assert mock_critic.evaluate.call_count == 2
    
    # The final body should NOT have 'delve' (caught by writer fix AND humanizer regex if writer missed it)
    assert "delve" not in result["primary_message"].lower()
    
    # Ensure success probability is High since critic passed
    assert result["success_probability"] == "High"

@pytest.mark.asyncio
async def test_jarvis_kernel_routing():
    """
    Tests that JarvisKernel correctly routes to the CommunicationEngine.
    """
    kernel = JarvisKernel()
    
    # We mock CommunicationEngine to avoid running actual logic
    with patch("app.capabilities.communication_engine.CommunicationEngine") as MockEngine:
        instance = MockEngine.return_value
        instance.execute = AsyncMock(return_value={"status": "success", "routed": True})
        
        result = await kernel.execute(
            user_id="founder_123",
            user_input="Write an outreach email to John Doe",
            capability_hint=Capability.OUTREACH
        )
        
        assert result["status"] == "success"
        assert result["routed"] is True
        assert instance.execute.call_count == 1
