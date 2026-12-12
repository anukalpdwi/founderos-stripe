import json
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from app.db.database import get_db_connection

# ============================================================================
# USER PREFERENCE SCHEMAS
# ============================================================================

class UIPreferences(BaseModel):
    theme: str = "dark"
    sidebar: str = "expanded"
    layout: str = "comfortable"

class ExecutionPreferences(BaseModel):
    review_before_send: bool = True
    preferred_model: str = "gemini-2-flash"
    writing_style: str = "professional"
    temperature: float = 0.2
    reasoning_level: str = "medium"  # low | medium | high
    use_markdown: bool = True
    tone: str = "professional"
    language: str = "en"
    verbosity: str = "concise"  # concise | detailed | verbose

class UserPreferences(BaseModel):
    ui: UIPreferences = Field(default_factory=UIPreferences)
    execution: ExecutionPreferences = Field(default_factory=ExecutionPreferences)

# ============================================================================
# SERVICE LAYER
# ============================================================================

class UserPreferencesService:
    @staticmethod
    def get_preferences(user_id: str) -> UserPreferences:
        """
        Retrieve all preferences for a user, falling back to defaults if not set.
        """
        conn = get_db_connection()
        row = conn.execute(
            "SELECT preferences FROM user_preferences WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        conn.close()
        
        if not row:
            return UserPreferences()
            
        try:
            data = json.loads(row["preferences"])
            return UserPreferences(**data)
        except Exception:
            return UserPreferences()

    @staticmethod
    def save_preferences(user_id: str, preferences: UserPreferences) -> UserPreferences:
        """
        Save preferences for a user.
        """
        serialized = json.dumps(preferences.model_dump())
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO user_preferences (user_id, preferences, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                preferences = EXCLUDED.preferences,
                updated_at = datetime('now')
        """, (user_id, serialized))
        conn.commit()
        conn.close()
        return preferences

    @staticmethod
    def get_execution_preferences(user_id: str) -> ExecutionPreferences:
        """Helper to get only execution preferences directly."""
        return UserPreferencesService.get_preferences(user_id).execution

    @staticmethod
    def get_ui_preferences(user_id: str) -> UIPreferences:
        """Helper to get only UI preferences directly."""
        return UserPreferencesService.get_preferences(user_id).ui
