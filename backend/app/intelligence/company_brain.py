import json
from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.db.database import get_db_connection

# ============================================================================
# COMPANY BRAIN SCHEMAS
# ============================================================================

class CompanyProfile(BaseModel):
    name: str = ""
    mission: str = ""
    vision: str = ""
    industry: str = ""
    revenue_stage: str = ""

class Product(BaseModel):
    name: str
    description: str = ""
    pricing: str = ""
    value_prop: str = ""

class ICP(BaseModel):
    target_audience: str = ""
    company_size: str = ""
    decision_makers: List[str] = Field(default_factory=list)
    pain_points: List[str] = Field(default_factory=list)

class Objection(BaseModel):
    objection: str
    response: str = ""

class CompetitorComparison(BaseModel):
    competitor_name: str
    our_advantages: List[str] = Field(default_factory=list)
    our_disadvantages: List[str] = Field(default_factory=list)

class BrandVoice(BaseModel):
    tone: str = "professional"
    style_guidelines: List[str] = Field(default_factory=list)
    forbidden_words: List[str] = Field(default_factory=list)

class CaseStudy(BaseModel):
    customer_name: str
    problem: str = ""
    solution: str = ""
    metrics: str = ""

class SalesPlaybook(BaseModel):
    stage: str
    steps: List[str] = Field(default_factory=list)
    talking_points: List[str] = Field(default_factory=list)

class FAQ(BaseModel):
    question: str
    answer: str = ""

# Map category names to their respective types for dynamic validation
SCHEMAS = {
    "profile": CompanyProfile,
    "products": List[Product],
    "icps": List[ICP],
    "objections": List[Objection],
    "competitors": List[CompetitorComparison],
    "brand_voice": BrandVoice,
    "case_studies": List[CaseStudy],
    "sales_playbook": List[SalesPlaybook],
    "faqs": List[FAQ]
}

# ============================================================================
# SERVICE LAYER
# ============================================================================

class CompanyBrainService:
    @staticmethod
    def save_category_data(user_id: str, category: str, data: Any) -> Any:
        """
        Validate and save company brain data for a category.
        """
        if category not in SCHEMAS:
            raise ValueError(f"Unknown Company Brain category: {category}")
        
        schema_type = SCHEMAS[category]
        
        # Validate data using Pydantic
        if isinstance(data, list):
            validated = [schema_type.__args__[0](**item) for item in data]
            serialized = json.dumps([item.model_dump() for item in validated])
        else:
            validated = schema_type(**data)
            serialized = json.dumps(validated.model_dump())
            
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO company_brain (user_id, category, content, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(user_id, category) DO UPDATE SET
                content = EXCLUDED.content,
                updated_at = datetime('now')
        """, (user_id, category, serialized))
        conn.commit()
        conn.close()
        
        return data

    @staticmethod
    def get_category_data(user_id: str, category: str) -> Optional[Any]:
        """
        Retrieve and parse company brain data for a specific category.
        """
        if category not in SCHEMAS:
            raise ValueError(f"Unknown Company Brain category: {category}")
            
        schema_type = SCHEMAS[category]
        conn = get_db_connection()
        row = conn.execute(
            "SELECT content FROM company_brain WHERE user_id = ? AND category = ?",
            (user_id, category)
        ).fetchone()
        conn.close()
        
        if not row:
            # Return fresh empty instances if no data exists
            if category in ["products", "icps", "objections", "competitors", "case_studies", "sales_playbook", "faqs"]:
                return []
            return schema_type().model_dump()
            
        parsed = json.loads(row["content"])
        return parsed

    @staticmethod
    def get_all_data(user_id: str) -> Dict[str, Any]:
        """
        Retrieve all categories for prompt injection or context building.
        """
        result = {}
        for category in SCHEMAS.keys():
            result[category] = CompanyBrainService.get_category_data(user_id, category)
        return result

    @staticmethod
    def delete_category_data(user_id: str, category: str) -> bool:
        """
        Delete company brain data for a category.
        """
        if category not in SCHEMAS:
            raise ValueError(f"Unknown Company Brain category: {category}")
            
        conn = get_db_connection()
        cursor = conn.execute(
            "DELETE FROM company_brain WHERE user_id = ? AND category = ?",
            (user_id, category)
        )
        conn.commit()
        conn.close()
        return cursor.rowcount > 0
