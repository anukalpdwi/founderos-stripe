"""
LinkedIn Personal Account Poster (MVP)

Posts to LinkedIn using a session cookie (li_at) for authentication.
This avoids the need for LinkedIn Developer OAuth or browser automation.

Setup: 
    1. Login to linkedin.com in your browser
    2. Open DevTools → Application → Cookies → linkedin.com
    3. Copy the value of the 'li_at' cookie
    4. Add to your .env: LINKEDIN_LI_AT=<cookie_value>
    5. Also copy 'JSESSIONID' cookie → LINKEDIN_JSESSIONID=<value>

These cookies last ~1 year and can be refreshed simply by logging in again.

Environment variables:
    LINKEDIN_LI_AT=<session cookie>
    LINKEDIN_JSESSIONID=<csrf token cookie>
"""

import os
import json
import logging
import httpx
from typing import Optional, Tuple

logger = logging.getLogger("linkedin_personal")


class LinkedInPersonalPoster:
    """
    Posts to LinkedIn using session cookies.
    No browser automation, no Developer OAuth — just HTTP requests with cookies.
    """

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/vnd.linkedin.normalized+json+2.1",
        "Accept-Language": "en-US,en;q=0.9",
        "X-Li-Lang": "en_US",
        "X-RestLi-Protocol-Version": "2.0.0",
    }

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None
        self._member_urn: Optional[str] = None

    def _get_cookies(self) -> dict:
        """Get LinkedIn session cookies from environment."""
        li_at = os.getenv("LINKEDIN_LI_AT", "")
        jsessionid = os.getenv("LINKEDIN_JSESSIONID", "")
        return {
            "li_at": li_at,
            "JSESSIONID": f'"{jsessionid}"' if jsessionid and not jsessionid.startswith('"') else jsessionid,
        }

    def _get_csrf_token(self) -> str:
        """Get CSRF token from JSESSIONID."""
        jsessionid = os.getenv("LINKEDIN_JSESSIONID", "")
        return jsessionid.strip('"')

    async def _get_client(self) -> httpx.AsyncClient:
        """Create or return HTTP client with session cookies."""
        if not self._client:
            cookies = self._get_cookies()
            self._client = httpx.AsyncClient(
                headers={
                    **self.HEADERS,
                    "csrf-token": self._get_csrf_token(),
                },
                cookies=cookies,
                follow_redirects=True,
                timeout=30.0,
            )
        return self._client

    async def _ensure_member_urn(self) -> Optional[str]:
        """Fetch the logged-in user's member URN if not already known."""
        if self._member_urn:
            return self._member_urn

        client = await self._get_client()
        try:
            response = await client.get(
                "https://www.linkedin.com/voyager/api/me",
            )
            if response.status_code == 200:
                raw = response.json()
                
                # LinkedIn Voyager response format: {"data": {...}, "included": [...]}
                data = raw.get("data", raw)
                
                # Try plainId first (most reliable)
                plain_id = data.get("plainId")
                if plain_id:
                    self._member_urn = f"urn:li:fsd_profile:{plain_id}"
                    logger.info(f"✅ LinkedIn: Member URN from plainId")
                    return self._member_urn
                
                # Try entityUrn from data
                entity_urn = data.get("entityUrn") or data.get("objectUrn")
                if entity_urn:
                    self._member_urn = entity_urn
                    logger.info(f"✅ LinkedIn: Member URN from data")
                    return self._member_urn
                
                # Search in included items for miniProfile
                included = raw.get("included", [])
                for item in included:
                    if item.get("firstName") or "miniProfile" in item.get("$type", ""):
                        urn = item.get("objectUrn") or item.get("entityUrn")
                        if urn:
                            self._member_urn = urn
                            logger.info(f"✅ LinkedIn: Member URN from included profile")
                            return self._member_urn
                
                # Last resort — if we got 200, the session is valid even without URN
                self._member_urn = "urn:li:member:me"
                logger.info("✅ LinkedIn: Session valid (using fallback URN)")
                return self._member_urn
            else:
                logger.warning(f"⚠️ Could not fetch profile: HTTP {response.status_code}")
                return None
        except Exception as e:
            logger.warning(f"⚠️ Error fetching member URN: {e}")
            return None

    def _is_configured(self) -> bool:
        """Check if the required cookies are present in .env."""
        li_at = os.getenv("LINKEDIN_LI_AT", "")
        jsessionid = os.getenv("LINKEDIN_JSESSIONID", "")
        return bool(li_at and jsessionid)

    async def post(self, content: str) -> Tuple[bool, str]:
        """
        Post text content to LinkedIn.

        Returns:
            (success: bool, message: str)
        """
        if not self._is_configured():
            return False, (
                "LinkedIn session cookies not configured. "
                "Add LINKEDIN_LI_AT and LINKEDIN_JSESSIONID to your .env file. "
                "Get them from browser DevTools → Application → Cookies → linkedin.com"
            )

        client = await self._get_client()

        # Verify we're logged in by fetching profile
        member_urn = await self._ensure_member_urn()
        if not member_urn:
            # Reset client to force re-init on next try
            self._client = None
            return False, "Session cookies expired or invalid. Please update LINKEDIN_LI_AT in .env."

        try:
            # Post using LinkedIn's internal content creation API
            payload = {
                "visibilityCode": "anyone",
                "postState": "PUBLISHED",
                "origin": "FEED",
                "allowedCommentersScope": "ALL",
                "commentary": content,
            }

            response = await client.post(
                "https://www.linkedin.com/voyager/api/contentcreation/normShares",
                json=payload,
                headers={
                    "Content-Type": "application/json",
                },
            )

            if response.status_code in (200, 201):
                logger.info("✅ LinkedIn: Post published successfully!")
                try:
                    result_data = response.json()
                    post_urn = result_data.get("urn", "")
                except Exception:
                    post_urn = ""
                return True, f"Posted successfully! {post_urn}"

            elif response.status_code == 403:
                logger.error("❌ LinkedIn: 403 Forbidden — session may have expired")
                self._client = None
                return False, "Session expired (403). Please update LINKEDIN_LI_AT cookie in .env."

            elif response.status_code == 429:
                return False, "LinkedIn rate limit reached. Try again later."

            else:
                error_text = response.text[:300]
                logger.error(f"❌ LinkedIn post failed ({response.status_code}): {error_text}")
                return False, f"Post failed ({response.status_code}): {error_text}"

        except Exception as e:
            logger.error(f"❌ LinkedIn posting error: {e}")
            return False, f"Error: {str(e)}"

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


# Singleton instance
linkedin_poster = LinkedInPersonalPoster()
