import os
import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GROQ_API_KEY")

headers = {"Authorization": f"Bearer {api_key}"}

# Test 1: simple chat completion
payload_simple = {
    "model": "openai/gpt-oss-20b",
    "messages": [{"role": "user", "content": "hi"}]
}
r1 = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload_simple)
print(f"Simple completion: {r1.status_code}")
if r1.status_code != 200:
    print(r1.text)

# Test 2: tools / function calling (which pydantic-ai uses by default for structured output)
payload_tools = {
    "model": "openai/gpt-oss-20b",
    "messages": [{"role": "user", "content": "hi"}],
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
r2 = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload_tools)
print(f"Tools completion: {r2.status_code}")
if r2.status_code != 200:
    print(r2.text)
