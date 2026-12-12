"""Test LinkedIn OAuth posting directly - bypass Jarvis to isolate the issue."""
import asyncio
import sqlite3
import os, sys

# Load .env
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

async def test_oauth_post():
    # 1. Get credentials from DB
    conn = sqlite3.connect('app/db/founderos.db')
    conn.row_factory = sqlite3.Row
    row = conn.execute("""
        SELECT access_token, refresh_token, page_id, account_name, expires_at
        FROM connected_accounts
        WHERE platform = 'linkedin' AND is_active = 1
        LIMIT 1
    """).fetchone()
    conn.close()
    
    if not row:
        print("ERROR: No LinkedIn account found in DB")
        return
    
    print(f"Found account: {row['account_name']}")
    print(f"Author URN: {row['page_id']}")
    print(f"Token prefix: {row['access_token'][:30]}...")
    print(f"Expires at: {row['expires_at']}")
    print()
    
    # 2. Try to post using LinkedInPublisher
    from app.services.content_publisher import LinkedInPublisher
    
    publisher = LinkedInPublisher()
    test_content = "🧪 Test post from FounderOS-AI OAuth integration - please ignore (will delete)"
    
    print(f"Attempting OAuth post to LinkedIn...")
    result = await publisher.post_text(
        access_token=row['access_token'],
        author_urn=row['page_id'],
        content=test_content
    )
    
    print(f"\nResult:")
    print(f"  Success: {result.success}")
    print(f"  Post ID: {result.post_id}")
    print(f"  URL: {result.url}")
    print(f"  Error: {result.error}")

    # 3. Also try the /me endpoint to verify token is valid
    print("\n--- Token validation ---")
    import httpx
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {row['access_token']}"}
        )
        print(f"UserInfo status: {resp.status_code}")
        if resp.status_code == 200:
            data = resp.json()
            print(f"  Name: {data.get('name')}")
            print(f"  Sub: {data.get('sub')}")
        else:
            print(f"  Response: {resp.text[:300]}")

asyncio.run(test_oauth_post())
