r"""
LinkedIn Cookie Extractor — One-Time Setup

Opens a browser window for you to manually login to LinkedIn.
Once logged in, it extracts the session cookies and saves them to .env.

Usage:
    cd backend
    venv\Scripts\python.exe extract_linkedin_cookies.py
"""

import sys
import os
from pathlib import Path

def main():
    # Check for playwright
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Installing playwright...")
        os.system(f"{sys.executable} -m pip install playwright")
        os.system(f"{sys.executable} -m playwright install chromium")
        from playwright.sync_api import sync_playwright

    env_path = Path(__file__).resolve().parent.parent / ".env"
    print(f"\n{'='*60}")
    print("  LinkedIn Cookie Extractor")
    print(f"{'='*60}")
    print(f"\n📁 Will save cookies to: {env_path}")
    print("\n🔐 A browser window will open.")
    print("   1. Login to LinkedIn with your credentials")
    print("   2. Once you see your LinkedIn feed, come back here")
    print("   3. Press Enter to extract cookies\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto("https://www.linkedin.com/login")

        input("✅ Press Enter AFTER you've logged in and see LinkedIn feed...")

        # Extract cookies
        cookies = context.cookies()
        li_at = ""
        jsessionid = ""

        for cookie in cookies:
            if cookie["name"] == "li_at":
                li_at = cookie["value"]
            elif cookie["name"] == "JSESSIONID":
                jsessionid = cookie["value"].strip('"')

        browser.close()

    if not li_at or not jsessionid:
        print("\n❌ Could not find session cookies. Make sure you were fully logged in.")
        return

    print(f"\n✅ Cookies extracted!")
    print(f"   li_at: {li_at[:20]}...")
    print(f"   JSESSIONID: {jsessionid[:20]}...")

    # Update .env file
    if env_path.exists():
        content = env_path.read_text()
        # Replace empty values
        content = content.replace("LINKEDIN_LI_AT=\n", f"LINKEDIN_LI_AT={li_at}\n")
        content = content.replace("LINKEDIN_LI_AT=\r\n", f"LINKEDIN_LI_AT={li_at}\r\n")
        content = content.replace("LINKEDIN_JSESSIONID=\n", f"LINKEDIN_JSESSIONID={jsessionid}\n")
        content = content.replace("LINKEDIN_JSESSIONID=\r\n", f"LINKEDIN_JSESSIONID={jsessionid}\r\n")
        
        # If values already exist, replace the existing line
        import re
        content = re.sub(r'LINKEDIN_LI_AT=.+', f'LINKEDIN_LI_AT={li_at}', content)
        content = re.sub(r'LINKEDIN_JSESSIONID=.+', f'LINKEDIN_JSESSIONID={jsessionid}', content)
        
        env_path.write_text(content)
        print(f"\n✅ Updated {env_path}")
    else:
        print(f"\n⚠️ .env not found at {env_path}")
        print(f"   Add these manually:")
        print(f"   LINKEDIN_LI_AT={li_at}")
        print(f"   LINKEDIN_JSESSIONID={jsessionid}")

    print(f"\n🎉 Done! Restart your backend to apply. LinkedIn posting is now ready!")


if __name__ == "__main__":
    main()
