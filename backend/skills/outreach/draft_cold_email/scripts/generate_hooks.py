import argparse
import sys
import json
import os
import logging

# Configure logging to stderr to keep stdout clean for JSON output
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("generate_hooks")

def generate_hooks(person_name, role, company_name, research_json):
    """
    Generate 3 highly personalized cold email hooks.
    Uses Gemini if research is provided, falls back to templates if not.
    """
    research_data = {}
    if research_json:
        try:
            research_data = json.loads(research_json)
        except Exception as e:
            logger.warning(f"Failed to parse research JSON: {e}")

    # If we have substantial research, use an LLM to generate hooks
    if research_data and (research_data.get("recent_triggers") or research_data.get("company_summary")):
        try:
            import google.generativeai as genai
            api_key = os.environ.get("GOOGLE_API_KEY")
            if api_key:
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel("gemini-2.0-flash")
                
                prompt = f"""
                You are an expert cold email prospector.
                Generate 3 unique, high-converting "Hook" sentences for a cold email.
                
                PROSPECT: {person_name} ({role} at {company_name})
                RESEARCH: {json.dumps(research_data, indent=2)}
                
                RULES:
                1. Each hook must be a single sentence.
                2. Be extremely specific. Mention a technology, a recent news item, or a likely pain point from the research.
                3. Avoid "I saw your profile" or "Congratulations on the role".
                4. Tone: Helpful, professional, slightly curious.
                
                Output ONLY a JSON list of strings: ["Hook 1", "Hook 2", "Hook 3"]
                """
                response = model.generate_content(prompt)
                text = response.text.strip()
                # Clean up potential markdown formatting
                if "```json" in text:
                    text = text.split("```json")[1].split("```")[0].strip()
                elif "[" in text and "]" in text:
                    text = text[text.find("["):text.rfind("]")+1]
                
                hooks = json.loads(text)
                if isinstance(hooks, list) and len(hooks) > 0:
                    print(json.dumps({"hooks": hooks}))
                    return
        except Exception as e:
            logger.warning(f"Gemini hook generation failed: {e}. Falling back to templates.")

    # Fallback to smart templates
    hooks = [
        f"Hi {person_name}, was looking into {company_name}'s recent work and noticed your focus on {research_data.get('industry', 'your industry')}—impressive scale.",
        f"Saw that {company_name} is tackling {research_data.get('company_summary', 'some interesting challenges')} right now; as {role}, I'd imagine {research_data.get('pain_points', ['operations'])[0]} is top of mind.",
        f"Noticed {company_name} in the news recently regarding {research_data.get('recent_triggers', ['growth'])[0]}—huge milestone for the team."
    ]
    print(json.dumps({"hooks": hooks}))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Generate cold email hooks.')
    parser.add_argument('--person_name', type=str, required=True)
    parser.add_argument('--role', type=str, required=True)
    parser.add_argument('--company_name', type=str, required=True)
    parser.add_argument('--research', type=str, required=False, default="")
    
    args = parser.parse_args()
    generate_hooks(args.person_name, args.role, args.company_name, args.research)
