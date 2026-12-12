"""
Critic Agent — Hallucination Detection & Factual Evaluation (Micro-Agent #3)

Single-Responsibility: This agent's ONLY job is to evaluate an email draft
against the original prospect research for factual accuracy.

Multi-Model: Uses a DIFFERENT model than the Writer Agent (Groq/Llama primary,
Gemini fallback) to prevent shared blind spots.

Returns structured CritiqueResult with pass/fail verdict and specific feedback
for the Reflexion loop.
"""

import json
import logging
import os
import yaml
from typing import Optional, List
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger("critic_agent")


# ============================================================================
# PYDANTIC MODELS — Strict Structured Outputs
# ============================================================================

class CritiqueIssue(BaseModel):
    """A single issue found by the critic."""
    type: str  # hallucination, tone, accuracy, cta
    detail: str
    severity: str = "medium"  # low, medium, high


class CritiqueResult(BaseModel):
    """Strict schema for Critic Agent output."""
    verdict: str  # "pass" or "fail"
    hallucination_score: float = Field(ge=0.0, le=1.0)
    issues: list[CritiqueIssue] = Field(default_factory=list)
    feedback: str = ""
    strengths: list[str] = Field(default_factory=list)


# ============================================================================
# PROMPT LOADER
# ============================================================================

def _load_prompt() -> dict:
    """Load the externalized prompt from YAML."""
    prompt_path = os.path.join(
        os.path.dirname(__file__), "prompts", "critic_agent.yaml"
    )
    try:
        with open(prompt_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load critic_agent.yaml: {e}")
        return {
            "system_prompt": "You are a factual accuracy reviewer. Return only valid JSON.",
            "user_template": "Research: {prospect_research}\nEmail Subject: {email_subject}\nBody: {email_body}\nTone: {requested_tone}\nEvaluate strictly."
        }


# ============================================================================
# CRITIC AGENT
# ============================================================================

class CriticAgent:
    """
    Evaluator Agent: Reviews email drafts against research data.
    
    KEY DESIGN DECISIONS:
    - Uses Groq (Llama) as PRIMARY model, Gemini as fallback.
      This is different from the Writer Agent (which uses Gemini primary).
      A "multi-model consortium" prevents shared blind spots.
    - hallucination_score > 0.2 = automatic FAIL
    - Returns structured feedback for the Reflexion loop
    """
    
    def __init__(self):
        self.groq_key = os.environ.get("GROQ_API_KEY")
        self.gemini_model = None
        self._configure_fallback()
    
    def _configure_fallback(self):
        """Configure Gemini as fallback only."""
        try:
            import google.generativeai as genai
            api_key = os.environ.get("GOOGLE_API_KEY")
            if api_key:
                genai.configure(api_key=api_key)
                self.gemini_model = genai.GenerativeModel("gemini-2.0-flash")
        except Exception as e:
            logger.warning(f"CriticAgent: Could not configure Gemini fallback: {e}")
    
    async def evaluate(
        self,
        prospect_research: dict,
        email_subject: str,
        email_body: str,
        requested_tone: str = "professional"
    ) -> CritiqueResult:
        """
        Evaluate an email draft against the prospect research.
        
        Returns CritiqueResult with verdict, hallucination_score, and actionable feedback.
        """
        prompt_config = _load_prompt()
        
        user_prompt = prompt_config["user_template"].format(
            prospect_research=json.dumps(prospect_research, indent=2),
            email_subject=email_subject,
            email_body=email_body,
            requested_tone=requested_tone
        )
        
        full_prompt = f"{prompt_config['system_prompt']}\n\n{user_prompt}"
        
        # Call AI (Groq PRIMARY for critic — different model than writer)
        raw_output = self._call_ai(full_prompt)
        
        # Parse with Pydantic validation
        return self._parse_and_validate(raw_output)
    
    def _parse_and_validate(self, raw_output: str) -> CritiqueResult:
        """Parse critic output with Pydantic. Fallback to conservative FAIL."""
        try:
            cleaned = raw_output.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```")]
                cleaned = "\n".join(lines)
            
            data = json.loads(cleaned)
            result = CritiqueResult(**data)
            
            # Enforce: score > 0.2 = automatic FAIL regardless of model's verdict
            if result.hallucination_score > 0.2 and result.verdict == "pass":
                logger.warning("Critic passed but score > 0.2 — overriding to FAIL")
                result.verdict = "fail"
                result.feedback += " [AUTO-OVERRIDE: hallucination_score exceeds 0.2 threshold]"
            
            return result
        except (json.JSONDecodeError, ValidationError) as e:
            logger.warning(f"Critic output malformed, defaulting to FAIL: {e}")
            # Conservative: if we can't parse the critique, FAIL the draft
            return CritiqueResult(
                verdict="fail",
                hallucination_score=0.5,
                issues=[CritiqueIssue(
                    type="accuracy",
                    detail="Critic agent could not evaluate — output was malformed. Defaulting to FAIL for safety.",
                    severity="high"
                )],
                feedback="Could not evaluate the draft properly. Please regenerate.",
                strengths=[]
            )
    
    def _call_ai(self, prompt: str) -> str:
        """
        Call AI: Groq PRIMARY (different model), Gemini FALLBACK.
        This multi-model approach prevents shared blind spots.
        """
        # PRIMARY: Groq (Llama) — different model family than Writer's Gemini
        if self.groq_key:
            try:
                import httpx
                resp = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.groq_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "openai/gpt-oss-120b",
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,  # Low temp for factual evaluation
                        "max_tokens": 1500,
                    },
                    timeout=30.0
                )
                return resp.json()["choices"][0]["message"]["content"]
            except Exception as e:
                logger.warning(f"Groq failed for critic: {e}")
        
        # FALLBACK: Gemini
        if self.gemini_model:
            try:
                response = self.gemini_model.generate_content(prompt)
                return response.text
            except Exception as e:
                logger.error(f"Gemini fallback also failed for critic: {e}")
        
        # FINAL FALLBACK: Hugging Face (Llama-3.1-8B-Instruct)
        try:
            hf_token = os.environ.get("HUGGINGFACE_API_TOKEN")
            if hf_token:
                from huggingface_hub import InferenceClient
                client = InferenceClient(token=hf_token)
                response = client.chat_completion(
                    model="meta-llama/Llama-3.1-8B-Instruct",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=1500,
                    temperature=0.2
                )
                return response.choices[0].message.content
        except Exception as e:
            logger.warning(f"Hugging Face fallback also failed for critic: {e}")

        return "{}"
