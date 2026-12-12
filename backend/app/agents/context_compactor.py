"""
Context Compactor Agent — Asynchronous Summarization Module

Single-Responsibility: This module's job is to read a prospect's interaction
history (Episodic Memory) and condense it into a compact Relationship State
to prevent "context rot" and reduce LLM token bloat in future communications.
"""

import json
import logging
import os
from typing import Optional, Dict
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger("context_compactor")


# ============================================================================
# PYDANTIC MODELS — Strict Structured Outputs
# ============================================================================

class RelationshipState(BaseModel):
    """The condensed state of a prospect relationship."""
    intent_level: str = Field(description="High, Medium, Low, or Unknown")
    relationship_stage: str = Field(description="New, Bumped, Replied, Meeting Set, or Lost")
    summary: str = Field(description="A 2-sentence summary of all interactions.")
    recommended_next_action: str = Field(description="Initial Email, Bump Email, Breakup Email, or Move to Manual")


# ============================================================================
# CONTEXT COMPACTOR AGENT
# ============================================================================

class ContextCompactorAgent:
    """
    Reads Episodic History and Semantic Facts from Mem0 and generates a condensed
    JSON state representing the current relationship.
    """
    
    def __init__(self):
        self.model = None
        self._configure_ai()
    
    def _configure_ai(self):
        try:
            import google.generativeai as genai
            api_key = os.environ.get("GOOGLE_API_KEY")
            if api_key:
                genai.configure(api_key=api_key)
                self.model = genai.GenerativeModel("gemini-2.0-flash")
                logger.info("ContextCompactorAgent: Gemini configured")
        except Exception as e:
            logger.warning(f"ContextCompactorAgent: Could not configure Gemini: {e}")
            
    async def summarize_relationship(self, user_id: str, prospect_email: str) -> Optional[RelationshipState]:
        """Fetch Mem0 data and run compaction."""
        from app.services.email_outreach_service import Mem0
        from app.services.toon_util import to_toon
        
        memory = Mem0.get_memory_context(user_id, prospect_email)
        semantic = memory.get("semantic", {})
        history = memory.get("episodic_history", [])
        
        # If no history, it's a new prospect
        if not history:
            return RelationshipState(
                intent_level="Unknown",
                relationship_stage="New",
                summary="Prospect has not been contacted yet.",
                recommended_next_action="Initial Email"
            )
            
        system_prompt = "You are an expert sales analyst. Return ONLY valid JSON mapping to intent_level, relationship_stage, summary, and recommended_next_action."
        user_prompt = f"""
Analyze the following relationship history and semantic facts for prospect {prospect_email}.
Summarize the current state concisely.

Semantic Facts:
{to_toon(semantic.get('extracted_facts', {}), 'extracted_facts')}

Interaction History:
{to_toon(history, 'episodic_history')}

Based on the chronological events, what is the prospect's intent and what should we do next?
Valid next actions: Initial Email, Bump Email, Breakup Email, Move to Manual.
"""
        full_prompt = f"{system_prompt}\n\n{user_prompt}"
        raw_output = self._call_ai(full_prompt)
        
        try:
            cleaned = raw_output.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```") and not l.strip().startswith("json")]
                cleaned = "\n".join(lines)
            
            data = json.loads(cleaned)
            state = RelationshipState(**data)
            
            # Persist the compaction result back to Mem0
            Mem0.update_relationship_state(
                user_id=user_id,
                prospect_email=prospect_email,
                state=state.summary,
                next_action=state.recommended_next_action
            )
            
            return state
        except (json.JSONDecodeError, ValidationError) as e:
            logger.warning(f"Compactor output malformed: {e}")
            return None

    def _call_ai(self, prompt: str) -> str:
        """Call AI with Gemini primary, Groq fallback."""
        if self.model:
            try:
                response = self.model.generate_content(prompt)
                return response.text
            except Exception as e:
                logger.warning(f"Gemini failed for compactor: {e}")
        
        try:
            import httpx
            groq_key = os.environ.get("GROQ_API_KEY")
            if groq_key:
                resp = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json={
                        "model": "openai/gpt-oss-120b",
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,
                        "max_tokens": 500,
                    },
                    timeout=30.0
                )
                return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"Groq also failed for compactor: {e}")
        
        # Hugging Face fallback (Llama-3.1-8B-Instruct)
        try:
            hf_token = os.environ.get("HUGGINGFACE_API_TOKEN")
            if hf_token:
                from huggingface_hub import InferenceClient
                client = InferenceClient(token=hf_token)
                response = client.chat_completion(
                    model="meta-llama/Llama-3.1-8B-Instruct",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=500,
                    temperature=0.2
                )
                return response.choices[0].message.content
        except Exception as e:
            logger.warning(f"Hugging Face fallback also failed for compactor: {e}")
            
        return "{}"
