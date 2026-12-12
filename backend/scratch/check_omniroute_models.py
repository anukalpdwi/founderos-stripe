import os
import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("OMNIROUTE_API_KEY")
base_url = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1").rstrip("/")

r = httpx.get(f"{base_url}/models", headers={"Authorization": f"Bearer {api_key}"})
print(f"Status: {r.status_code}")
if r.status_code == 200:
    models = [m["id"] for m in r.json().get("data", [])]
    print(f"Total models: {len(models)}")
    for m in models:
        if any(k in m.lower() for k in ["gemini", "auto", "gpt", "claude", "llama"]):
            print(f" - {m}")
