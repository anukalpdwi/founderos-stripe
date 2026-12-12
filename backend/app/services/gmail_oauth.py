"""
Gmail OAuth Service — Secure OAuth 2.1 + Fernet-encrypted token storage.

Handles:
- Generating Google consent URL (gmail.send scope)
- Processing OAuth callback (exchange code → tokens)
- Storing tokens encrypted at rest (AES-256 via Fernet)
- Auto-refreshing expired access tokens
- Checking connection status
"""

import os
import json
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pathlib import Path

from dotenv import load_dotenv
# Ensure .env is loaded — critical for FERNET_KEY, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
load_dotenv(override=True)
# Also check parent directory (project root)
_env_parent = Path(__file__).resolve().parent.parent.parent.parent / ".env"
if _env_parent.exists():
    load_dotenv(_env_parent, override=True)

from cryptography.fernet import Fernet
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

logger = logging.getLogger("gmail_oauth")


# ============================================================================
# ENCRYPTION — AES-256 via Fernet
# ============================================================================

def _get_fernet() -> Fernet:
    """
    Get the Fernet encryption key from environment variables.
    This key is critical for decrypting OAuth tokens.
    """
    key = os.environ.get("FERNET_KEY")
    if not key:
        # Check root .env explicitly as a fallback
        _env = Path(__file__).resolve().parent.parent.parent.parent / ".env"
        if _env.exists():
            from dotenv import dotenv_values
            env_vars = dotenv_values(_env)
            key = env_vars.get("FERNET_KEY")
            
    if not key:
        logger.critical("🚨 FERNET_KEY NOT FOUND! Gmail tokens cannot be decrypted.")
        raise ValueError("FERNET_KEY missing from .env. Secure token storage requires a stable key.")
        
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_token(token: str) -> str:
    """Encrypt a token string using Fernet (AES-256)."""
    f = _get_fernet()
    return f.encrypt(token.encode()).decode()


def decrypt_token(encrypted: str) -> str:
    """Decrypt a Fernet-encrypted token."""
    f = _get_fernet()
    return f.decrypt(encrypted.encode()).decode()


# ============================================================================
# OAUTH 2.1 FLOW
# ============================================================================

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly"
]
REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "http://localhost:8000/api/v1/outreach/gmail/callback")


def _get_client_config() -> dict:
    """Build OAuth client config from environment variables."""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    
    if not client_id or not client_secret:
        raise ValueError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in .env")
    
    return {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [REDIRECT_URI],
        }
    }


def get_auth_url(user_id: str) -> str:
    """
    Generate the Google OAuth consent URL.
    The user_id is encoded in the 'state' parameter for the callback.
    To fix PKCE issues, we also embed a code_verifier in the state.
    """
    import secrets
    import hashlib
    import base64

    # Allow HTTP for local development (required for localhost)
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
    os.environ['OAUTHLIB_RELAX_TOKEN_SCOPE'] = '1'
    
    # 1. Generate PKCE verifier and challenge
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode()).digest()
    ).decode().rstrip('=')

    flow = Flow.from_client_config(
        _get_client_config(),
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )
    
    # 2. Embed the verifier into the state so we can retrieve it in the callback
    # Format: user_id:code_verifier
    combined_state = f"{user_id}:{code_verifier}"

    auth_url, _ = flow.authorization_url(
        access_type="offline",      # Get refresh token
        prompt="consent",           # Force consent to always get refresh token
        state=combined_state,       # Pass both through OAuth flow
        include_granted_scopes="true",
        code_challenge=code_challenge,
        code_challenge_method="S256"
    )
    
    return auth_url


def exchange_code_for_tokens(code: str, state: str = "") -> Dict[str, Any]:
    """
    Exchange the authorization code for access + refresh tokens.
    'state' should contain 'user_id:code_verifier'.
    """
    # Required for local HTTP development
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
    os.environ['OAUTHLIB_RELAX_TOKEN_SCOPE'] = '1'
    
    # Extract verifier from state if present
    code_verifier = None
    if ":" in state:
        _, code_verifier = state.split(":", 1)

    flow = Flow.from_client_config(
        _get_client_config(),
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )
    
    # Provide the verifier back to Google to complete PKCE
    flow.fetch_token(code=code, code_verifier=code_verifier)
    creds = flow.credentials
    
    return {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_expiry": creds.expiry.isoformat() if creds.expiry else None,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
    }


def get_valid_credentials(user_id: str) -> Optional[Credentials]:
    """
    Load stored OAuth tokens for a user, decrypt them, and auto-refresh if expired.
    Returns a valid google.oauth2.credentials.Credentials object, or None.
    """
    from app.db.database import get_db_connection
    
    conn = get_db_connection()
    # 1. Direct check by user_id
    row = conn.execute(
        "SELECT * FROM user_gmail_tokens WHERE user_id = ?", (user_id,)
    ).fetchone()
    
    # 2. Resilient Fallback: If no token found for this ID, check if the login email has a token
    if not row:
        user_row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
        if user_row:
            user_email = user_row["email"]
            row = conn.execute(
                "SELECT * FROM user_gmail_tokens WHERE gmail_address = ?",
                (user_email,)
            ).fetchone()
            
            if row:
                # Critical: Link it!
                conn.execute(
                    "UPDATE user_gmail_tokens SET user_id = ? WHERE gmail_address = ?",
                    (user_id, user_email)
                )
                conn.commit()
                logger.info(f"🔄 Auto-unified Gmail token for user_id {user_id} during credential retrieval")

    conn.close()
    
    if not row:
        return None
    
    row = dict(row)
    
    try:
        access_token = decrypt_token(row["access_token"])
        refresh_token = decrypt_token(row["refresh_token"])
    except Exception as e:
        logger.error(f"Failed to decrypt tokens for user {user_id}: {e}")
        return None
    
    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ.get("GOOGLE_CLIENT_ID"),
        client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
        scopes=SCOPES
    )
    
    # Auto-refresh if expired
    if creds.expired and creds.refresh_token:
        import google.auth.transport.requests
        try:
            creds.refresh(google.auth.transport.requests.Request())
            # Update stored tokens with refreshed values
            _store_tokens(
                user_id=user_id,
                access_token=creds.token,
                refresh_token=creds.refresh_token or refresh_token,
                token_expiry=creds.expiry.isoformat() if creds.expiry else None,
                gmail_address=row.get("gmail_address", "")
            )
            logger.info(f"Auto-refreshed Gmail token for user {user_id}")
        except Exception as e:
            logger.error(f"Failed to refresh Gmail token for user {user_id}: {e}")
            return None
    
    return creds


# ============================================================================
# TOKEN STORAGE (encrypted at rest)
# ============================================================================

def _store_tokens(
    user_id: str,
    access_token: str,
    refresh_token: str,
    token_expiry: Optional[str],
    gmail_address: str
):
    """Store OAuth tokens encrypted in the database."""
    from app.db.database import get_db_connection
    
    encrypted_access = encrypt_token(access_token)
    encrypted_refresh = encrypt_token(refresh_token)
    
    conn = get_db_connection()
    conn.execute("""
        INSERT OR REPLACE INTO user_gmail_tokens 
        (user_id, access_token, refresh_token, token_expiry, gmail_address, connected_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        encrypted_access,
        encrypted_refresh,
        token_expiry,
        gmail_address,
        datetime.now(timezone.utc).isoformat()
    ))
    conn.commit()
    conn.close()


def save_oauth_tokens(user_id: str, tokens: Dict[str, Any], gmail_address: str = ""):
    """
    Public API: Save OAuth tokens after successful consent flow.
    Encrypts tokens before storage.
    """
    _store_tokens(
        user_id=user_id,
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        token_expiry=tokens.get("token_expiry"),
        gmail_address=gmail_address
    )
    logger.info(f"Stored encrypted Gmail tokens for user {user_id}")


def get_gmail_status(user_id: str) -> Dict[str, Any]:
    """Check if a user has Gmail connected and return status info."""
    from app.db.database import get_db_connection
    
    conn = get_db_connection()
    # 1. Direct check by user_id
    row = conn.execute(
        "SELECT gmail_address, connected_at FROM user_gmail_tokens WHERE user_id = ?",
        (user_id,)
    ).fetchone()
    
    # 2. Resilient Fallback: If no token found for this ID, check if the login email has a token
    if not row:
        user_row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
        if user_row:
            user_email = user_row["email"]
            row = conn.execute(
                "SELECT gmail_address, connected_at FROM user_gmail_tokens WHERE gmail_address = ?",
                (user_email,)
            ).fetchone()
            
            if row:
                # Critical: If we found a token by email, update the user_id to match the current session
                # This fixes "stale ID" issues automatically without requiring logout/login
                conn.execute(
                    "UPDATE user_gmail_tokens SET user_id = ? WHERE gmail_address = ?",
                    (user_id, user_email)
                )
                conn.commit()
                logger.info(f"🔄 Auto-unified Gmail token for user_id {user_id} via email {user_email}")

    conn.close()
    
    if not row:
        return {"connected": False}
    
    row = dict(row)
    return {
        "connected": True,
        "gmail_address": row.get("gmail_address", ""),
        "connected_at": row.get("connected_at", "")
    }


def test_gmail_connection(user_id: str) -> Dict[str, Any]:
    """
    Perform a live API call to check if Gmail is actually working.
    Returns: {"ok": bool, "email": str, "error": str}
    """
    creds = get_valid_credentials(user_id)
    if not creds:
        return {"ok": False, "error": "No credentials found. Connect Gmail first."}
    
    try:
        from googleapiclient.discovery import build
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        return {
            "ok": True, 
            "email": profile.get("emailAddress", ""),
            "history_id": profile.get("historyId", "")
        }
    except Exception as e:
        logger.error(f"Gmail test connection failed: {e}")
        return {"ok": False, "error": str(e)}


def disconnect_gmail(user_id: str) -> bool:
    """Remove stored Gmail tokens for a user."""
    from app.db.database import get_db_connection
    
    conn = get_db_connection()
    conn.execute("DELETE FROM user_gmail_tokens WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    logger.info(f"Disconnected Gmail for user {user_id}")
    return True
