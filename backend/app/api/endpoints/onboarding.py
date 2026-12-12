"""
Onboarding API Endpoints for FounderOS
Handles saving user onboarding data and converting to memories.
"""
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional, List
import logging
import json

from app.services.auth_service import get_current_user
from app.services.memory_service import save_onboarding_data, set_memory, MemoryType
from app.db.database import get_db_connection

logger = logging.getLogger("onboarding")

router = APIRouter(prefix="/api/v1/onboarding", tags=["Onboarding"])


class OnboardingData(BaseModel):
    name: str
    bio: str
    current_projects: Optional[str] = None
    expertise: Optional[List[str]] = []
    content_pillars: Optional[List[str]] = []
    tone: Optional[str] = None
    platforms: Optional[List[str]] = []
    posting_frequency: Optional[str] = None
    founder_stage: Optional[str] = "pre_revenue"  # idea | pre_revenue | revenue | fundraising


@router.post("/complete")
async def save_onboarding(data: OnboardingData, authorization: Optional[str] = Header(None)):
    """
    Save onboarding data for a user.
    This creates both user_profile and memory entries for personalization.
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
    
    user_id = user.id
    
    try:
        # Save to user_profiles table
        conn = get_db_connection()
        # Explicit column mapping to avoid order issues
        sql = """
            INSERT INTO user_profiles (
                user_id, name, bio, current_projects, expertise, content_pillars, style_data, founder_stage, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                name = EXCLUDED.name,
                bio = EXCLUDED.bio,
                current_projects = EXCLUDED.current_projects,
                expertise = EXCLUDED.expertise,
                content_pillars = EXCLUDED.content_pillars,
                style_data = EXCLUDED.style_data,
                founder_stage = EXCLUDED.founder_stage,
                updated_at = datetime('now')
        """
        
        style_json = json.dumps({
            "tone": data.tone,
            "platforms": data.platforms,
            "posting_frequency": data.posting_frequency
        })

        conn.execute(sql, (
            user_id,
            data.name,
            data.bio,
            data.current_projects,
            ",".join(data.expertise or []),
            ",".join(data.content_pillars or []),
            style_json,
            data.founder_stage or "pre_revenue"
        ))
        conn.commit()
        conn.close()
        
        # Save as memories for AI personalization
        onboarding_dict = {
            "name": data.name,
            "bio": data.bio,
            "current_projects": data.current_projects,
            "expertise": data.expertise,
            "content_pillars": data.content_pillars,
            "tone": data.tone,
            "platforms": data.platforms,
            "posting_frequency": data.posting_frequency
        }
        save_onboarding_data(user_id, onboarding_dict)
        
        logger.info(f"✅ Onboarding data saved for user {user_id}")
        
        return {
            "success": True,
            "message": "Onboarding data saved successfully"
        }
        
    except Exception as e:
        logger.error(f"Failed to save onboarding data: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to save data: {str(e)}")


@router.get("/data")
async def get_onboarding_data(authorization: Optional[str] = Header(None)):
    """
    Get the current user's onboarding data.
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
    
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM user_profiles WHERE user_id = ?", 
        (user.id,)
    ).fetchone()
    conn.close()
    
    if not row:
        return {"has_data": False}
    
    return {
        "has_data": True,
        "data": dict(row)
    }
