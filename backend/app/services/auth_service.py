"""
Authentication Service for FounderOS
Handles JWT tokens, password hashing, and user management.
"""
import os
import uuid
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import logging

from jose import jwt, JWTError
import bcrypt
from pydantic import BaseModel

from app.db.database import get_db_connection

logger = logging.getLogger("auth_service")

# JWT settings
from dotenv import load_dotenv
from pathlib import Path

_env_path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
load_dotenv(_env_path, override=True)

SECRET_KEY = os.getenv("JWT_SECRET", "founderos-super-secret-key-change-in-production")
if os.getenv("ENVIRONMENT", "").lower() == "production" and SECRET_KEY == "founderos-super-secret-key-change-in-production":
    raise RuntimeError("JWT_SECRET must be configured in production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 7


# ============================================================================
# MODELS
# ============================================================================

class UserCreate(BaseModel):
    email: str
    password: str
    name: Optional[str] = None


class UserLogin(BaseModel):
    email: str
    password: str


class GoogleAuthData(BaseModel):
    token: str  # Google ID token


class User(BaseModel):
    id: str
    email: str
    name: Optional[str] = None
    avatar_url: Optional[str] = None
    auth_provider: str = "email"
    onboarding_completed: bool = False
    created_at: Optional[datetime] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User
    needs_onboarding: bool = True


# ============================================================================
# PASSWORD UTILITIES
# ============================================================================

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))


# ============================================================================
# JWT UTILITIES
# ============================================================================

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None


# ============================================================================
# USER MANAGEMENT
# ============================================================================

def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Get a user by email."""
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    """Get a user by ID."""
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def get_user_by_google_id(google_id: str) -> Optional[Dict[str, Any]]:
    """Get a user by Google ID."""
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM users WHERE google_id = ?", (google_id,)).fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def create_user(email: str, password: Optional[str] = None, name: Optional[str] = None,
                auth_provider: str = "email", google_id: Optional[str] = None,
                avatar_url: Optional[str] = None) -> Dict[str, Any]:
    """Create a new user."""
    user_id = str(uuid.uuid4())
    password_hash = hash_password(password) if password else None
    
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO users (id, email, password_hash, name, avatar_url, auth_provider, google_id, created_at, last_login)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (user_id, email, password_hash, name, avatar_url, auth_provider, google_id, datetime.now(), datetime.now()))
    conn.commit()
    conn.close()
    
    logger.info(f"✅ Created new user: {email} via {auth_provider}")
    
    return {
        "id": user_id,
        "email": email,
        "name": name,
        "avatar_url": avatar_url,
        "auth_provider": auth_provider,
        "onboarding_completed": False,
        "created_at": datetime.now()
    }


def update_last_login(user_id: str):
    """Update user's last login timestamp."""
    conn = get_db_connection()
    conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (datetime.now(), user_id))
    conn.commit()
    conn.close()


def complete_onboarding(user_id: str) -> bool:
    """Mark user's onboarding as completed."""
    conn = get_db_connection()
    conn.execute("UPDATE users SET onboarding_completed = 1 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    logger.info(f"✅ Onboarding completed for user: {user_id}")
    return True


def get_onboarding_status(user_id: str) -> bool:
    """Check if user has completed onboarding."""
    conn = get_db_connection()
    row = conn.execute("SELECT onboarding_completed FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return bool(row["onboarding_completed"]) if row else False


# ============================================================================
# AUTHENTICATION FLOWS
# ============================================================================

def signup_with_email(email: str, password: str, name: Optional[str] = None) -> tuple[Optional[Token], Optional[str]]:
    """Sign up a new user with email/password."""
    # Check if user already exists
    existing = get_user_by_email(email)
    if existing:
        return None, "Email already registered"
    
    # Validate password strength
    if len(password) < 6:
        return None, "Password must be at least 6 characters"
    
    # Create user
    user_data = create_user(email=email, password=password, name=name, auth_provider="email")
    
    # Create token
    token = create_access_token({"sub": user_data["id"], "email": email})
    
    return Token(
        access_token=token,
        user=User(**user_data),
        needs_onboarding=True  # New user always needs onboarding
    ), None


def login_with_email(email: str, password: str) -> tuple[Optional[Token], Optional[str]]:
    """Login with email/password."""
    user = get_user_by_email(email)
    
    if not user:
        return None, "Invalid email or password"
    
    if not user.get("password_hash"):
        return None, "This account uses Google Sign-In. Please sign in with Google."
    
    if not verify_password(password, user["password_hash"]):
        return None, "Invalid email or password"
    
    # Update last login
    update_last_login(user["id"])
    
    # Create token
    token = create_access_token({"sub": user["id"], "email": email})
    
    logger.info(f"✅ User logged in: {email}")
    
    return Token(
        access_token=token,
        user=User(
            id=user["id"],
            email=user["email"],
            name=user.get("name"),
            avatar_url=user.get("avatar_url"),
            auth_provider=user.get("auth_provider", "email"),
            onboarding_completed=bool(user.get("onboarding_completed", 0))
        ),
        needs_onboarding=not bool(user.get("onboarding_completed", 0))
    ), None


def login_with_google(google_user_data: dict) -> tuple[Optional[Token], Optional[str]]:
    """
    Login or signup with Google OAuth.
    google_user_data should contain: email, name, picture, sub (Google ID)
    """
    email = google_user_data.get("email")
    google_id = google_user_data.get("sub")
    name = google_user_data.get("name")
    avatar_url = google_user_data.get("picture")
    
    if not email or not google_id:
        return None, "Invalid Google user data"
    
    # Check if user exists by Google ID
    user = get_user_by_google_id(google_id)
    
    if not user:
        # Check if email exists (link accounts)
        user = get_user_by_email(email)
        if user:
            # Update existing user with Google ID
            conn = get_db_connection()
            conn.execute(
                "UPDATE users SET google_id = ?, avatar_url = COALESCE(avatar_url, ?) WHERE id = ?",
                (google_id, avatar_url, user["id"])
            )
            conn.commit()
            conn.close()
            user["google_id"] = google_id
            user["avatar_url"] = user.get("avatar_url") or avatar_url
        else:
            # Create new user
            user = create_user(
                email=email,
                name=name,
                auth_provider="google",
                google_id=google_id,
                avatar_url=avatar_url
            )
    
    # Update last login
    update_last_login(user["id"])
    
    # Create token
    token = create_access_token({"sub": user["id"], "email": email})
    
    logger.info(f"✅ Google login: {email}")
    
    # Determine if onboarding is needed (new user = always needs, existing = check status)
    is_new_user = user.get("onboarding_completed") is None or user.get("onboarding_completed") == 0
    
    return Token(
        access_token=token,
        user=User(
            id=user["id"],
            email=user["email"],
            name=user.get("name"),
            avatar_url=user.get("avatar_url"),
            auth_provider="google",
            onboarding_completed=bool(user.get("onboarding_completed", 0))
        ),
        needs_onboarding=is_new_user
    ), None


def get_current_user(token: str) -> Optional[User]:
    """Get the current user from a JWT token."""
    payload = decode_access_token(token)
    if not payload:
        return None
    
    user_id = payload.get("sub")
    if not user_id:
        return None
    
    user = get_user_by_id(user_id)
    if not user:
        return None
    
    return User(
        id=user["id"],
        email=user["email"],
        name=user.get("name"),
        avatar_url=user.get("avatar_url"),
        auth_provider=user.get("auth_provider", "email")
    )
