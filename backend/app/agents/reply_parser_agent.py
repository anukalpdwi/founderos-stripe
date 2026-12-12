"""
Reply Parser Agent — Intent Extraction & Follow-Up Execution Planning

Analyzes incoming email replies and generates structured actionable intent to surface
in the Founder Feed.
"""

import json
import logging
import os
from pydantic import BaseModel, Field

logger = logging.getLogger("reply_parser")

class ReplyAnalysis(BaseModel):
    category: str = Field(description="'Meeting Request', 'Pricing Question', 'Rejection', 'Needs Info', 'Other'")
    intent_level: str = Field(description="'High', 'Medium', 'Low'")
    suggested_action: str = Field(description="Actionable question to ask founder, e.g. 'Patrick wants to meet. Should I generate a booking link for Thursday at 2 PM?'")
    key_points: list[str] = Field(default_factory=list)

def _call_ai(prompt: str) -> str:
    # Try Anthropic first
    try:
        from anthropic import Anthropic
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
        if anthropic_key and anthropic_key != "your_anthropic_api_key_here":
            client = Anthropic(api_key=anthropic_key)
            response = client.messages.create(
                model="claude-3-5-sonnet-latest",
                max_tokens=1000,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text.strip()
    except Exception as e:
        logger.warning(f"Anthropic failed for reply parser: {e}")

    try:
        import google.generativeai as genai
        api_key = os.environ.get("GOOGLE_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
            gemini = genai.GenerativeModel("gemini-2.0-flash")
            response = gemini.generate_content(prompt)
            return response.text
    except Exception as e:
        logger.warning(f"Gemini failed for reply parser: {e}")
        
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
                    "temperature": 0.3,
                    "max_tokens": 1000,
                },
                timeout=30.0
            )
            return resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"Groq also failed for reply parser: {e}")
    return "{}"

class ReplyParserAgent:
    @staticmethod
    def parse_reply(prospect_name: str, snippet: str) -> ReplyAnalysis:
        prompt = f"""
You are an expert sales assistant analyzing an inbound email reply from a prospect named {prospect_name}.

Email Snippet:
"{snippet}"

Analyze the reply and output a single valid JSON object exactly matching this schema:
{{
  "category": "Meeting Request" or "Pricing Question" or "Rejection" or "Needs Info" or "Other",
  "intent_level": "High" or "Medium" or "Low",
  "suggested_action": "A proactive, actionable question to ask the founder. e.g. 'Patrick wants to meet. Should I generate a booking link for Thursday at 2 PM?'",
  "key_points": ["point 1", "point 2"]
}}

Return ONLY valid JSON. No markdown.
"""
        raw = _call_ai(prompt)
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                lines = [l for l in lines if not l.strip().startswith("```")]
                cleaned = "\n".join(lines)
            data = json.loads(cleaned)
            return ReplyAnalysis(**data)
        except Exception as e:
            logger.error(f"Failed to parse AI output: {e}\nRaw: {raw}")
            return ReplyAnalysis(
                category="Other", 
                intent_level="Medium", 
                suggested_action=f"{prospect_name} replied. Please review the email manually.",
                key_points=[]
            )
