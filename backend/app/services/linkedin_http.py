"""
LinkedIn HTTP Poster - Posts directly using session cookies.
No Playwright, no OAuth, no browser automation.

Uses li_at and JSESSIONID cookies from .env to call LinkedIn's API.
"""

import os
import httpx
import json
import logging
from typing import Tuple

logger = logging.getLogger("linkedin_http")


async def post_to_linkedin(content: str) -> Tuple[bool, str]:
    """
    Post content to LinkedIn using session cookies from .env.
    
    Args:
        content: The text content to post
        
    Returns:
        Tuple of (success: bool, message: str)
    """
    li_at = os.getenv("LINKEDIN_LI_AT", "").strip()
    jsessionid = os.getenv("LINKEDIN_JSESSIONID", "").strip()
    
    if not li_at or not jsessionid:
        return False, "LinkedIn cookies not set. Add LINKEDIN_LI_AT and LINKEDIN_JSESSIONID to .env"
    
    # Build cookie string
    cookie_str = f'li_at={li_at}; JSESSIONID="{jsessionid}"'
    
    # CSRF token is the JSESSIONID value
    csrf_token = jsessionid
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/vnd.linkedin.normalized+json+2.1",
        "Content-Type": "application/json; charset=UTF-8",
        "Cookie": cookie_str,
        "Csrf-Token": csrf_token,
        "X-Li-Lang": "en_US",
        "X-Li-Track": '{"clientVersion":"1.13.8677","mpVersion":"1.13.8677","osName":"web","timezoneOffset":5.5,"deviceFormFactor":"DESKTOP","mpName":"voyager-web","displayDensity":1}',
        "X-Restli-Protocol-Version": "2.0.0",
    }
    
    # First, get our user URN by checking the /me endpoint
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            # Get user profile to get the URN
            me_resp = await client.get(
                "https://www.linkedin.com/voyager/api/me",
                headers=headers,
            )
            
            if me_resp.status_code == 401:
                return False, "LinkedIn session expired. Please update LINKEDIN_LI_AT cookie in .env"
            
            if me_resp.status_code != 200:
                logger.warning(f"LinkedIn /me returned {me_resp.status_code}: {me_resp.text[:200]}")
                return False, f"LinkedIn API returned status {me_resp.status_code}. Session may be expired."
            
            me_data = me_resp.json()
            
            # Extract the miniProfile URN
            mini_profile = me_data.get("miniProfile", {})
            entity_urn = mini_profile.get("entityUrn", "")
            # entityUrn looks like "urn:li:fs_miniProfile:ABC123"
            # We need "urn:li:member:ABC123" for posting
            member_id = entity_urn.split(":")[-1] if entity_urn else ""
            
            if not member_id:
                # Try alternative way
                member_id = mini_profile.get("objectUrn", "").split(":")[-1]
            
            if not member_id:
                return False, "Could not determine LinkedIn user ID from session"
            
            author_urn = f"urn:li:person:{member_id}"
            logger.info(f"LinkedIn user: {mini_profile.get('firstName', '')} {mini_profile.get('lastName', '')} ({author_urn})")
            
            # Create the post payload
            post_payload = {
                "visibleToConnectionsOnly": False,
                "externalAudienceProviders": [],
                "commentaryV2": {
                    "text": content,
                    "attributesV2": [],
                },
                "origin": "FEED",
                "allowedCommentersScope": "ALL",
                "postState": "PUBLISHED",
                "media": [],
            }
            
            # Post to the shares endpoint
            post_resp = await client.post(
                "https://www.linkedin.com/voyager/api/contentcreation/normShares",
                headers=headers,
                json=post_payload,
            )
            
            if post_resp.status_code in (200, 201):
                logger.info("LinkedIn post successful!")
                return True, "Post published successfully!"
            elif post_resp.status_code == 401:
                return False, "LinkedIn session expired. Update LINKEDIN_LI_AT cookie in .env"
            elif post_resp.status_code == 403:
                return False, "LinkedIn blocked the request. Session may be invalid."
            else:
                logger.warning(f"LinkedIn post returned {post_resp.status_code}: {post_resp.text[:300]}")
                return False, f"LinkedIn API error (HTTP {post_resp.status_code}). Try updating cookies."
                
    except httpx.TimeoutException:
        return False, "Request timed out. Check your internet connection."
    except Exception as e:
        logger.error(f"LinkedIn HTTP post error: {e}")
        return False, f"Error: {str(e)[:100]}"


async def check_connection() -> Tuple[bool, str]:
    """Check if LinkedIn cookies are valid."""
    li_at = os.getenv("LINKEDIN_LI_AT", "").strip()
    jsessionid = os.getenv("LINKEDIN_JSESSIONID", "").strip()
    
    if not li_at or not jsessionid:
        return False, "Cookies not configured"
    
    cookie_str = f'li_at={li_at}; JSESSIONID="{jsessionid}"'
    csrf_token = jsessionid
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cookie": cookie_str,
        "Csrf-Token": csrf_token,
    }
    
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                "https://www.linkedin.com/voyager/api/me",
                headers=headers,
            )
            if resp.status_code == 200:
                data = resp.json()
                name = data.get("miniProfile", {}).get("firstName", "User")
                return True, f"Connected as {name}"
            else:
                return False, "Session expired"
    except Exception:
        return False, "Could not reach LinkedIn"
