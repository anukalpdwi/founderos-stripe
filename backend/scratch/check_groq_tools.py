import os
import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GROQ_API_KEY")

headers = {"Authorization": f"Bearer {api_key}"}
r = httpx.get("https://api.groq.com/openai/v1/models", headers=headers)
models = [m["id"] for m in r.json().get("data", [])]
print("Groq models:", models)

# Test tool calling on standard Groq models
for m in ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "llama-3.2-3b-preview"]:
    if m in models:
        payload_tools = {
            "model": m,
            "messages": [{"role": "user", "content": "say hi and return score 10"}],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "final_result",
                        "parameters": {
                            "type": "object",
                            "properties": {"message": {"type": "string"}, "score": {"type": "integer"}},
                            "required": ["message", "score"]
                        }
                    }
                }
            ],
            "tool_choice": {"type": "function", "function": {"name": "final_result"}}
        }
        res = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload_tools)
        print(f"Model {m}: status={res.status_code}")
        if res.status_code != 200:
            print(" ", res.text[:200])
        else:
            print("  tool_calls:", res.json()["choices"][0]["message"].get("tool_calls"))
