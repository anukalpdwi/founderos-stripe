import os
import asyncio
from dotenv import load_dotenv

load_dotenv()

async def test_gemini():
    print("Testing google.genai or google.generativeai...")
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
        model = genai.GenerativeModel("gemini-3.6-flash")
        resp = await model.generate_content_async("Say 'Gemini OK' in 2 words")
        print("Gemini response:", resp.text)
    except Exception as e:
        print("Gemini error:", e)

async def test_groq():
    print("Testing groq...")
    try:
        from groq import AsyncGroq
        client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))
        resp = await client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[{"role": "user", "content": "Say 'Groq OK' in 2 words"}],
            max_tokens=20
        )
        print("Groq response:", resp.choices[0].message.content)
    except Exception as e:
        print("Groq error:", e)

async def main():
    await test_gemini()
    await test_groq()

if __name__ == "__main__":
    asyncio.run(main())
