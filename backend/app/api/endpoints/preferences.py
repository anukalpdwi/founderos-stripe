"""
User Preferences API — Endpoints for managing UI and execution preferences.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.intelligence.preferences import (
    UserPreferences, UIPreferences, ExecutionPreferences,
    UserPreferencesService
)

router = APIRouter()

# ============================================================================
# REQUEST/RESPONSE MODELS
# ============================================================================

class PreferencesUpdateRequest(BaseModel):
    ui: Optional[dict] = None
    execution: Optional[dict] = None

# ============================================================================
# ENDPOINTS
# ============================================================================

@router.get("/")
async def get_preferences(user_id: str = "default"):
    """Retrieve all user preferences (UI + Execution)."""
    try:
        prefs = UserPreferencesService.get_preferences(user_id)
        return {"status": "ok", "data": prefs.model_dump()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/")
async def save_preferences(request: PreferencesUpdateRequest, user_id: str = "default"):
    """Update user preferences. Partial updates are supported."""
    try:
        current = UserPreferencesService.get_preferences(user_id)

        if request.ui:
            current.ui = UIPreferences(**{**current.ui.model_dump(), **request.ui})
        if request.execution:
            current.execution = ExecutionPreferences(**{**current.execution.model_dump(), **request.execution})

        saved = UserPreferencesService.save_preferences(user_id, current)
        return {"status": "saved", "data": saved.model_dump()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
