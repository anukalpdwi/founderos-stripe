"""
Outreach Writer Agent — Email Copywriting (Micro-Agent #2)

Single-Responsibility: This agent's ONLY job is to write a cold email.
Zero Tools: Pure language generation — no external tool calls.
Uses Gemini AI (primary), Groq fallback. Prompt loaded from external YAML.
Supports Reflexion: accepts critic feedback + episodic memory for improvement.
"""

import json
import logging
import os
import yaml
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger("outreach_writer_agent")


# ============================================================================
# PYDANTIC MODELS — Strict Structured Outputs
# ============================================================================

class EmailDraft(BaseModel):
    """Strict schema for Writer Agent output."""
    subject: str
    body: str
    cta: str
    personalization_hooks: list[str] = Field(default_factory=list)
    tone: str = "professional"


# ============================================================================
# PROMPT LOADER
# ============================================================================

def _load_prompt() -> dict:
    """Load the externalized prompt from YAML."""
    prompt_path = os.path.join(
        os.path.dirname(__file__), "prompts", "outreach_writer.yaml"
    )
    try:
        with open(prompt_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load outreach_writer.yaml: {e}")
        return {
            "system_prompt": "You are a cold email copywriter. Return only valid JSON.",
            "user_template": "Write a cold email. Goal: {campaign_goal}. Tone: {tone}. Research: {prospect_research}. Lessons: {episodic_memory}"
        }


# ============================================================================
# WRITER AGENT
# ============================================================================

class OutreachWriterAgent:
    """
    Agent 2: Outreach & Engagement.
    Single responsibility, ZERO tools — pure language generation.
    
    Accepts:
        - ProspectResearch JSON from Agent 1
        - Campaign goal and tone
        - Critic feedback (for Reflexion iterations)
        - Episodic memory (lessons from past campaigns)
    
    Returns:
        - EmailDraft (Pydantic validated)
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
                logger.info("OutreachWriterAgent: Gemini configured")
        except Exception as e:
            logger.warning(f"OutreachWriterAgent: Could not configure Gemini: {e}")
    
    async def write_email(
        self,
        prospect_research: dict,
        campaign_goal: str,
        tone: str = "professional",
        critic_feedback: Optional[str] = None,
        episodic_memory: Optional[str] = None,
        relationship_state: Optional[str] = None,
        user_id: Optional[str] = None,
        additional_context: Optional[str] = None
    ) -> EmailDraft:
        """
        Generate a personalized cold email.
        
        If critic_feedback is provided, this is a Reflexion iteration —
        the agent uses the feedback to avoid previous mistakes.
        """
        # --- NEW: Progressive Disclosure architecture ---
        from app.agents.skill_library import read_skill_details, execute_skill_script
        from app.services.toon_util import to_toon
        
        # 1. Read the Procedural Memory (SOP) dynamically from the file system
        skill_sop = read_skill_details("outreach", "draft_cold_email")
        
        # Build the research summary FIRST — needed by hook generation below
        research_str = json.dumps(prospect_research, indent=2)
        
        # 2. Execute the modular skill script to generate hooks safely
        person_name = prospect_research.get("prospect_name", "Jane")
        role = prospect_research.get("role", "Founder")
        company_name = prospect_research.get("company_name", "Acme Corp")
        
        try:
            hooks_json_str = execute_skill_script(
                "outreach", "draft_cold_email", "generate_hooks.py",
                ["--person_name", person_name, "--role", role, "--company_name", company_name, "--research", research_str]
            )
            # Basic cleanup in case of stdout noise
            if "{" in hooks_json_str and "}" in hooks_json_str:
                 clean_json = hooks_json_str[hooks_json_str.find("{"):hooks_json_str.rfind("}")+1]
                 hooks_data = json.loads(clean_json)
                 precomputed_hooks = "\n".join([f"- {h}" for h in hooks_data.get("hooks", [])])
            else:
                 precomputed_hooks = "- Standard hook generated."
        except Exception as e:
            logger.warning(f"Skill execution failed, using fallback hooks. {e}")
            precomputed_hooks = "- Standard hook generated."
            
        prompt_config = _load_prompt()

        
        # Build episodic memory string
        memory_str = episodic_memory or "No previous lessons available."
        
        # Build user prompt from template
        user_prompt = prompt_config["user_template"].format(
            campaign_goal=campaign_goal,
            tone=tone,
            prospect_research=to_toon(prospect_research, "prospect_research"),
            episodic_memory=memory_str,
            relationship_state=relationship_state or "New contact. First interaction."
        )
        
        # Fetch Founder Company Context from UCP
        founder_context = ""
        if user_id:
            try:
                from app.services.ucp_service import UCPService
                ucp_ctx = UCPService.get_user_context(user_id)
                if ucp_ctx:
                    founder_context = f"\n\n--- FOUNDER_COMPANY_CONTEXT (Represent this company) ---\n{ucp_ctx}\nYou MUST write the email presenting yourself as a member of this company. Pitching its exact value proposition."
            except Exception as e:
                logger.warning(f"Could not load UCP for writer: {e}")

        # Inject the dynamically loaded SKILL SOP and generated Hooks into the prompt
        user_prompt += founder_context
        if additional_context:
            user_prompt += f"\n\n--- ADDITIONAL CONVERSATION CONTEXT & INSTRUCTIONS ---\n{additional_context}"
        user_prompt += f"\n\n--- SKILL INSTRUCTIONS (FOLLOW EXACTLY) ---\n{skill_sop}"
        user_prompt += f"\n\n--- PRE-COMPUTED HOOKS (CHOOSE ONE) ---\n{precomputed_hooks}"
        
        # If we have critic feedback, append the Reflexion context
        if critic_feedback:
            user_prompt += f"""

IMPORTANT — CRITIC FEEDBACK FROM PREVIOUS DRAFT:
The following issues were found in your previous attempt. DO NOT repeat these mistakes:
{critic_feedback}

Rewrite the email, fixing ALL issues listed above while keeping the personalization.
"""
        
        full_prompt = f"{prompt_config['system_prompt']}\n\n{user_prompt}"
        
        # Call AI
        raw_output = self._call_ai(full_prompt)
        
        # Parse with Pydantic validation + auto-retry
        return self._parse_and_validate(raw_output, prospect_research, campaign_goal, tone)
    
    def _parse_and_validate(
        self,
        raw_output: str,
        prospect_research: dict,
        campaign_goal: str,
        tone: str,
    ) -> EmailDraft:
        """Parse AI output into strict Pydantic model. Fallback on failure."""
        try:
            import re
            # Extract JSON object using regex to ignore conversational text
            match = re.search(r'\{.*\}', raw_output, re.DOTALL)
            if match:
                cleaned = match.group(0)
                data = json.loads(cleaned)
                return EmailDraft(**data)
            else:
                raise ValueError("No JSON object found in AI output")
        except Exception as e:
            logger.warning(f"Writer output malformed, using fallback: {e}\nRaw: {raw_output}")
            return self._fallback_draft(prospect_research, campaign_goal, tone)
    
    def _fallback_draft(
        self, prospect_research: dict, campaign_goal: str, tone: str
    ) -> EmailDraft:
        """Deterministic fallback when AI fails."""
        name = prospect_research.get("prospect_name", "there")
        company = prospect_research.get("company_name", "your company")
        return EmailDraft(
            subject=f"Quick question for {name}",
            body=f"Hi {name},\n\nI came across {company} and was impressed by what your team is building.\n\n{campaign_goal}\n\nWould you be open to a quick 15-minute call this week?\n\nBest regards",
            cta="15-minute call this week",
            personalization_hooks=["company name"],
            tone=tone
        )
    
    def _call_ai(self, prompt: str) -> str:
        """Call AI with Anthropic primary, Gemini/Groq fallback."""
        
        # Try Anthropic first
        try:
            from anthropic import Anthropic
            anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
            if anthropic_key and anthropic_key != "your_anthropic_api_key_here":
                client = Anthropic(api_key=anthropic_key)
                response = client.messages.create(
                    model="claude-3-5-sonnet-latest",
                    max_tokens=2000,
                    messages=[{"role": "user", "content": prompt}],
                )
                return response.content[0].text.strip()
        except Exception as e:
            logger.warning(f"Anthropic failed for writer: {e}")

        # Try Gemini next
        if self.model:
            try:
                response = self.model.generate_content(prompt)
                return response.text
            except Exception as e:
                logger.warning(f"Gemini failed for writer: {e}")
        
        # Groq fallback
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
                        "temperature": 0.7,
                        "max_tokens": 1500,
                    },
                    timeout=30.0
                )
                return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"Groq also failed for writer: {e}")
        
        # Hugging Face fallback
        try:
            hf_token = os.environ.get("HUGGINGFACE_API_TOKEN")
            if hf_token:
                from huggingface_hub import InferenceClient
                client = InferenceClient(token=hf_token)
                response = client.chat_completion(
                    model="meta-llama/Llama-3.1-8B-Instruct",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=1500,
                    temperature=0.7
                )
                return response.choices[0].message.content
        except Exception as e:
            logger.warning(f"Hugging Face fallback also failed for writer: {e}")
            
        return "{}"
