"""
Jarvis API endpoints — Chat interface for the FounderOS Orchestrator.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging

from app.agents.jarvis import jarvis, ConversationMemory

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# REQUEST/RESPONSE MODELS
# =============================================================================

class ChatRequest(BaseModel):
    user_id: str
    message: str
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    intent: str
    agent_used: str
    conversation_id: str
    metadata: Dict[str, Any] = {}


from fastapi.responses import StreamingResponse

@router.post("/chat")
async def chat_with_jarvis(request: ChatRequest):
    """
    Send a message to Jarvis and get a streaming response.
    If no conversation_id provided, a new conversation is created.
    Streams status updates before yielding the final JSON response.
    """
    try:
        # Return a StreamingResponse using the generator
        return StreamingResponse(
            jarvis.stream_process_message(
                user_id=request.user_id,
                message=request.message,
                conversation_id=request.conversation_id
            ),
            media_type="application/x-ndjson"
        )
    except Exception as e:
        logger.error(f"Jarvis chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Jarvis encountered an error: {str(e)}")


@router.get("/conversations/{user_id}")
async def get_conversations(user_id: str):
    """Get all conversations for a user."""
    try:
        conversations = ConversationMemory.get_user_conversations(user_id)
        return {"conversations": conversations}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/conversations/{user_id}/{conversation_id}")
async def get_conversation_messages(user_id: str, conversation_id: str):
    """Get all messages in a conversation."""
    try:
        messages = ConversationMemory.get_conversation_history(conversation_id, limit=100)
        return {"conversation_id": conversation_id, "messages": messages}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/conversations/{user_id}/{conversation_id}")
async def delete_conversation(user_id: str, conversation_id: str):
    """Soft-delete a conversation."""
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        conn.execute(
            "UPDATE jarvis_conversations SET is_active = 0 WHERE id = ? AND user_id = ?",
            (conversation_id, user_id)
        )
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
