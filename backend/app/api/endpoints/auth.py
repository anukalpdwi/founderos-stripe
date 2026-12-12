"""
Authentication API Endpoints for FounderOS
Handles user signup, login, and Google OAuth.
"""
from fastapi import APIRouter, HTTPException, Header, Request
from pydantic import BaseModel, EmailStr
from typing import Optional
import os
import logging

# Google OAuth
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

from app.services.auth_service import (
    signup_with_email,
    login_with_email,
    login_with_google,
    get_current_user,
    User,
    Token
)

logger = logging.getLogger("auth")

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")


# ============================================================================
# REQUEST MODELS
# ============================================================================

class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    name: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class DemoRequest(BaseModel):
    email: EmailStr


@router.post("/demo", response_model=Token)
async def demo_login(request: DemoRequest):
    """Create an isolated, short-lived demo user without claiming email ownership."""
    if os.getenv("ENABLE_DEMO_ACCESS", "").lower() != "true":
        raise HTTPException(status_code=403, detail="Demo access is disabled")

    from datetime import timedelta
    from uuid import uuid4
    from app.db.database import get_db_connection
    from app.services.auth_service import create_access_token, create_user

    demo_email = f"demo-{uuid4().hex}@founderos.invalid"
    user_data = create_user(email=demo_email, name=request.email.split("@")[0], auth_provider="demo")
    connection = get_db_connection()
    try:
        connection.execute("UPDATE users SET onboarding_completed=1 WHERE id=?", (user_data["id"],))
        connection.commit()
    finally:
        connection.close()

    user_data["onboarding_completed"] = True
    token = create_access_token({"sub": user_data["id"], "email": demo_email, "demo": True}, timedelta(hours=12))
    return Token(access_token=token, user=User(**user_data), needs_onboarding=False)


class GoogleAuthRequest(BaseModel):
    code: Optional[str] = None  # OAuth2 authorization code
    credential: Optional[str] = None  # Legacy: Google ID token from GSI
    redirect_uri: Optional[str] = None  # Required for code exchange


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post("/signup", response_model=Token)
async def signup(request: SignupRequest):
    """
    Register a new user with email and password.
    Returns JWT token on success.
    """
    result, error = signup_with_email(
        email=request.email,
        password=request.password,
        name=request.name
    )
    
    if error:
        raise HTTPException(status_code=400, detail=error)
    
    return result


@router.post("/login", response_model=Token)
async def login(request: LoginRequest):
    """
    Login with email and password.
    Returns JWT token on success.
    """
    result, error = login_with_email(
        email=request.email,
        password=request.password
    )
    
    if error:
        raise HTTPException(status_code=401, detail=error)
    
    return result


@router.post("/google", response_model=Token)
async def google_auth(request: GoogleAuthRequest):
    """
    Authenticate with Google OAuth.
    Supports two flows:
    1. OAuth2 authorization code exchange (code + redirect_uri)
    2. Legacy GSI ID token verification (credential)
    """
    try:
        google_data = None

        # Flow 1: Authorization code exchange
        if request.code and request.redirect_uri:
            import httpx
            GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")

            # Exchange code for tokens
            async with httpx.AsyncClient() as client:
                token_response = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": request.code,
                        "client_id": GOOGLE_CLIENT_ID,
                        "client_secret": GOOGLE_CLIENT_SECRET,
                        "redirect_uri": request.redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )

                if token_response.status_code != 200:
                    logger.error(f"Token exchange failed: {token_response.text}")
                    raise HTTPException(status_code=400, detail="Failed to exchange authorization code")

                tokens = token_response.json()
                access_token = tokens.get("access_token")

                if not access_token:
                    raise HTTPException(status_code=400, detail="No access token received from Google")

                # Get user info using access token
                userinfo_response = await client.get(
                    "https://www.googleapis.com/oauth2/v2/userinfo",
                    headers={"Authorization": f"Bearer {access_token}"},
                )

                if userinfo_response.status_code != 200:
                    logger.error(f"Userinfo fetch failed: {userinfo_response.text}")
                    raise HTTPException(status_code=400, detail="Failed to get user info from Google")

                userinfo = userinfo_response.json()
                google_data = {
                    "email": userinfo.get("email"),
                    "name": userinfo.get("name", ""),
                    "picture": userinfo.get("picture", ""),
                    "sub": userinfo.get("id"),
                    "email_verified": userinfo.get("verified_email", True),
                }

        # Flow 2: Legacy GSI ID token verification
        elif request.credential:
            if not GOOGLE_CLIENT_ID:
                logger.warning("GOOGLE_CLIENT_ID not set. Cannot verify Google token.")
                raise HTTPException(status_code=400, detail="Google OAuth not configured")
            google_data = id_token.verify_oauth2_token(
                request.credential,
                google_requests.Request(),
                GOOGLE_CLIENT_ID
            )
        else:
            raise HTTPException(status_code=400, detail="Either 'code' or 'credential' is required")

        # Authenticate/create user
        result, error = login_with_google(google_data)

        if error:
            raise HTTPException(status_code=400, detail=error)

        return result

    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Google token verification failed: {e}")
        raise HTTPException(status_code=401, detail="Invalid Google token")
    except Exception as e:
        logger.error(f"Google auth error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



@router.get("/me", response_model=User)
async def get_me(authorization: Optional[str] = Header(None)):
    """
    Get the current authenticated user.
    Requires Authorization header with Bearer token.
    """
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")
    
    # Extract token from "Bearer <token>"
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid authorization header format")
    
    token = parts[1]
    user = get_current_user(token)
    
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    return user


@router.post("/logout")
async def logout():
    """
    Logout the current user.
    For JWT auth, this is a no-op on the server side.
    The frontend should delete the stored token.
    """
    return {"success": True, "message": "Logged out successfully"}


@router.get("/check")
async def check_auth(authorization: Optional[str] = Header(None)):
    """
    Check if the user is authenticated.
    Returns user info if authenticated, or error if not.
    """
    if not authorization:
        return {"authenticated": False}
    
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return {"authenticated": False}
    
    token = parts[1]
    user = get_current_user(token)
    
    if not user:
        return {"authenticated": False}
    
    return {
        "authenticated": True,
        "user": user.model_dump(),
        "needs_onboarding": not user.onboarding_completed
    }


@router.post("/onboarding/complete")
async def complete_user_onboarding(authorization: Optional[str] = Header(None)):
    """
    Mark the current user's onboarding as complete.
    Called after user finishes the onboarding questions.
    """
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")
    
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid authorization header format")
    
    token = parts[1]
    user = get_current_user(token)
    
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    # Import here to avoid circular imports
    from app.services.auth_service import complete_onboarding
    complete_onboarding(user.id)
    
    return {"success": True, "message": "Onboarding completed"}
