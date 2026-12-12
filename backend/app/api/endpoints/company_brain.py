"""
Company Brain API — CRUD endpoints for managing the company's operating manual.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, Optional

from app.intelligence.company_brain import CompanyBrainService, SCHEMAS

router = APIRouter()

# ============================================================================
# REQUEST/RESPONSE MODELS
# ============================================================================

class BrainCategoryRequest(BaseModel):
    category: str
    data: Any

class BrainCategoryResponse(BaseModel):
    category: str
    data: Any
    status: str = "ok"

# ============================================================================
# ENDPOINTS
# ============================================================================

@router.get("/")
async def get_full_brain(user_id: str = "default"):
    """Retrieve the full Company Brain for a user."""
    try:
        all_data = CompanyBrainService.get_all_data(user_id)
        return {"status": "ok", "data": all_data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{category}")
async def get_brain_category(category: str, user_id: str = "default"):
    """Retrieve a specific Company Brain category."""
    if category not in SCHEMAS:
        raise HTTPException(status_code=400, detail=f"Unknown category: {category}. Valid: {list(SCHEMAS.keys())}")
    try:
        data = CompanyBrainService.get_category_data(user_id, category)
        return BrainCategoryResponse(category=category, data=data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/")
async def save_brain_category(request: BrainCategoryRequest, user_id: str = "default"):
    """Upsert a Company Brain category."""
    if request.category not in SCHEMAS:
        raise HTTPException(status_code=400, detail=f"Unknown category: {request.category}. Valid: {list(SCHEMAS.keys())}")
    try:
        saved = CompanyBrainService.save_category_data(user_id, request.category, request.data)
        return BrainCategoryResponse(category=request.category, data=saved, status="saved")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{category}")
async def delete_brain_category(category: str, user_id: str = "default"):
    """Delete a Company Brain category."""
    if category not in SCHEMAS:
        raise HTTPException(status_code=400, detail=f"Unknown category: {category}. Valid: {list(SCHEMAS.keys())}")
    deleted = CompanyBrainService.delete_category_data(user_id, category)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"No data found for category: {category}")
    return {"status": "deleted", "category": category}
