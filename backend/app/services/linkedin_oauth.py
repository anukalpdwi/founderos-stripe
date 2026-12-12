"""
LinkedIn OAuth 2.0 Service

Handles LinkedIn authentication using the 3-legged OAuth flow:
1. Generate authorization URL → user visits and grants permission
2. Exchange authorization code for access token
3. Refresh tokens when expired
4. Fetch user profile to get LinkedIn URN for posting

Required Environment Variables:
- LINKEDIN_CLIENT_ID
- LINKEDIN_CLIENT_SECRET
- LINKEDIN_REDIRECT_URI (default: http://localhost:8000/api/v1/accounts/linkedin/callback)

Scopes used:
- openid: OpenID Connect
- profile: User's name and photo
- w_member_social: Posting on behalf of user (requires API approval)
"""

import os
import logging
from typing import Optional, Tuple, Dict, Any
from datetime import datetime, timedelta
from urllib.parse import urlencode
import httpx

logger = logging.getLogger("linkedin_oauth")

# Check for required environment variables
if not os.getenv("LINKEDIN_CLIENT_ID") or not os.getenv("LINKEDIN_CLIENT_SECRET"):
    logger.warning("⚠️ LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET not set. LinkedIn OAuth will not work.")


class LinkedInOAuth:
    """
    LinkedIn OAuth 2.0 implementation.
    
    Usage:
        oauth = LinkedInOAuth()
        
        # Step 1: Get authorization URL
        auth_url = oauth.get_authorization_url(state="user123")
        # Redirect user to auth_url
        
        # Step 2: After callback with code
        success, result = await oauth.exchange_code_for_token(code)
        if success:
            access_token = result["access_token"]
            
        # Step 3: Get user profile for author URN
        profile = await oauth.get_user_profile(access_token)
        author_urn = f"urn:li:person:{profile['sub']}"
    """
    
    AUTHORIZATION_URL = "https://www.linkedin.com/oauth/v2/authorization"
    TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
    USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
    
    def __init__(self):
        self.client_id = os.getenv("LINKEDIN_CLIENT_ID", "")
        self.client_secret = os.getenv("LINKEDIN_CLIENT_SECRET", "")
        self.redirect_uri = os.getenv(
            "LINKEDIN_REDIRECT_URI", 
            "http://localhost:8000/api/v1/accounts/linkedin/callback"
        )
        # Scopes for posting - w_member_social requires LinkedIn approval
        self.scopes = ["openid", "profile", "w_member_social"]
    
    def get_authorization_url(self, state: str = "") -> str:
        """
        Generate the LinkedIn OAuth authorization URL.
        
        Args:
            state: A unique value to prevent CSRF attacks (usually user_id)
            
        Returns:
            The full authorization URL to redirect the user to
        """
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "state": state,
            "scope": " ".join(self.scopes)
        }
        return f"{self.AUTHORIZATION_URL}?{urlencode(params)}"
    
    async def exchange_code_for_token(self, code: str) -> Tuple[bool, Dict[str, Any]]:
        """
        Exchange the authorization code for an access token.
        
        Args:
            code: The authorization code from the OAuth callback
            
        Returns:
            Tuple of (success: bool, result: dict)
            On success, result contains: access_token, expires_in, refresh_token, scope
            On failure, result contains: error, error_description
        """
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    self.TOKEN_URL,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                        "redirect_uri": self.redirect_uri
                    }
                )
                
                data = response.json()
                
                if response.status_code == 200 and "access_token" in data:
                    # Calculate expiration datetime
                    expires_in = data.get("expires_in", 5184000)  # Default 60 days
                    expires_at = datetime.now() + timedelta(seconds=expires_in)
                    
                    logger.info("✅ LinkedIn OAuth token exchange successful")
                    return True, {
                        "access_token": data["access_token"],
                        "expires_in": expires_in,
                        "expires_at": expires_at.isoformat(),
                        "refresh_token": data.get("refresh_token"),
                        "scope": data.get("scope", "")
                    }
                else:
                    error_msg = data.get("error_description", data.get("error", "Token exchange failed"))
                    logger.error(f"❌ LinkedIn OAuth error: {error_msg}")
                    return False, {"error": error_msg}
                    
            except Exception as e:
                logger.error(f"❌ LinkedIn OAuth exception: {e}")
                return False, {"error": str(e)}
    
    async def refresh_access_token(self, refresh_token: str) -> Tuple[bool, Dict[str, Any]]:
        """
        Refresh an expired access token.
        
        Args:
            refresh_token: The refresh token from the initial OAuth flow
            
        Returns:
            Tuple of (success: bool, result: dict) with new tokens
        """
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    self.TOKEN_URL,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                        "client_id": self.client_id,
                        "client_secret": self.client_secret
                    }
                )
                
                data = response.json()
                
                if response.status_code == 200 and "access_token" in data:
                    expires_in = data.get("expires_in", 5184000)
                    expires_at = datetime.now() + timedelta(seconds=expires_in)
                    
                    logger.info("✅ LinkedIn token refresh successful")
                    return True, {
                        "access_token": data["access_token"],
                        "expires_in": expires_in,
                        "expires_at": expires_at.isoformat(),
                        "refresh_token": data.get("refresh_token", refresh_token),
                        "scope": data.get("scope", "")
                    }
                else:
                    error_msg = data.get("error_description", "Token refresh failed")
                    logger.error(f"❌ LinkedIn token refresh error: {error_msg}")
                    return False, {"error": error_msg}
                    
            except Exception as e:
                logger.error(f"❌ LinkedIn token refresh exception: {e}")
                return False, {"error": str(e)}
    
    async def get_user_profile(self, access_token: str) -> Tuple[bool, Dict[str, Any]]:
        """
        Fetch the authenticated user's LinkedIn profile.
        
        The 'sub' field in the response is the user's LinkedIn ID,
        which is used to construct the author URN for posting.
        
        Args:
            access_token: Valid LinkedIn access token
            
        Returns:
            Tuple of (success: bool, profile: dict)
            Profile contains: sub (LinkedIn ID), name, picture, email, etc.
        """
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    self.USERINFO_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}"
                    }
                )
                
                if response.status_code == 200:
                    data = response.json()
                    logger.info(f"✅ LinkedIn profile fetched: {data.get('name', 'Unknown')}")
                    return True, {
                        "sub": data.get("sub"),  # LinkedIn user ID
                        "name": data.get("name"),
                        "given_name": data.get("given_name"),
                        "family_name": data.get("family_name"),
                        "picture": data.get("picture"),
                        "email": data.get("email"),
                        "email_verified": data.get("email_verified", False),
                        # Construct the author URN for posting
                        "author_urn": f"urn:li:person:{data.get('sub')}"
                    }
                else:
                    error_data = response.json() if response.text else {}
                    error_msg = error_data.get("message", f"Failed with status {response.status_code}")
                    logger.error(f"❌ LinkedIn profile fetch error: {error_msg}")
                    return False, {"error": error_msg}
                    
            except Exception as e:
                logger.error(f"❌ LinkedIn profile fetch exception: {e}")
                return False, {"error": str(e)}


# Export singleton instance
linkedin_oauth = LinkedInOAuth()
