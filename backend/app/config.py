import os
from dotenv import load_dotenv

load_dotenv()

# Feature Flags for Pydantic DeepAgents Migration
# Set terminal environment variable or .env entry: USE_DEEPAGENTS_MARKETING=true
USE_DEEPAGENTS_MARKETING = os.getenv("USE_DEEPAGENTS_MARKETING", "false").lower() == "true"
USE_DEEPAGENTS_SALES = os.getenv("USE_DEEPAGENTS_SALES", "false").lower() == "true"
USE_DEEPAGENTS_RESEARCH = os.getenv("USE_DEEPAGENTS_RESEARCH", "false").lower() == "true"
USE_DEEPAGENTS_OUTREACH = os.getenv("USE_DEEPAGENTS_OUTREACH", "false").lower() == "true"

# Master toggle for testing if needed
USE_DEEPAGENTS_MASTER = os.getenv("USE_DEEPAGENTS_MASTER", "false").lower() == "true"

# Prioritize Groq fallback if set to true (used when Anthropic/Gemini keys are invalid/exhausted)
PRIORITIZE_GROQ = os.getenv("PRIORITIZE_GROQ", "false").lower() == "true"

# Ensure OpenAI provider environment variables route to OmniRoute gateway when configured
def setup_gateway_environment():
    omniroute_key = os.getenv("OMNIROUTE_API_KEY")
    if omniroute_key:
        if "OPENAI_API_KEY" not in os.environ or not os.environ["OPENAI_API_KEY"]:
            os.environ["OPENAI_API_KEY"] = omniroute_key
        if "OPENAI_BASE_URL" not in os.environ or not os.environ["OPENAI_BASE_URL"]:
            os.environ["OPENAI_BASE_URL"] = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
    if "GOOGLE_API_KEY" in os.environ and "GEMINI_API_KEY" not in os.environ:
        os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]
    if "HUGGINGFACE_API_TOKEN" in os.environ and "HF_TOKEN" not in os.environ:
        os.environ["HF_TOKEN"] = os.environ["HUGGINGFACE_API_TOKEN"]

setup_gateway_environment()

def get_candidate_models(default_sequence: list) -> list:
    """Adjust candidate model sequence based on prioritization flags, gateways, and circuit breaker health."""
    clean_sequence = []
    
    # Gateway priority: only offer omniroute gateway endpoint if not prioritizing direct groq
    prioritize_groq = PRIORITIZE_GROQ or os.getenv("PRIORITIZE_GROQ", "false").lower() == "true"
    has_omniroute = bool(os.getenv("OMNIROUTE_API_KEY")) and not prioritize_groq
    if has_omniroute and "openai:gemini/gemini-3.6-flash" not in clean_sequence:
        clean_sequence.append("openai:gemini/gemini-3.6-flash")

    for model in default_sequence:
        if "20b" in model or "compound-mini" in model or "groq-compound-mini" in model:
            if "groq:openai/gpt-oss-20b" not in clean_sequence:
                clean_sequence.append("groq:openai/gpt-oss-20b")
        elif "120b" in model or "llama" in model or "compound" in model or "groq" in model:
            if "groq:openai/gpt-oss-120b" not in clean_sequence:
                clean_sequence.append("groq:openai/gpt-oss-120b")
        elif "gemini" in model:
            if "google-gla:gemini-3.6-flash" not in clean_sequence:
                clean_sequence.append("google-gla:gemini-3.6-flash")
        else:
            if model not in clean_sequence:
                clean_sequence.append(model)

    if prioritize_groq:
        groq_models = [m for m in clean_sequence if "groq" in m]
        other_models = [m for m in clean_sequence if "groq" not in m]
        clean_sequence = groq_models + other_models

    # Filter dynamically via circuit breaker
    try:
        from app.intelligence.circuit_breaker import circuit_breaker
        return circuit_breaker.filter_candidate_models(clean_sequence)
    except Exception:
        return clean_sequence


