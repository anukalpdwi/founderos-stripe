import json
import hashlib
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, model_validator

from app.intelligence.company_brain import (
    CompanyProfile, Product, ICP, Objection, CompetitorComparison,
    BrandVoice, CaseStudy, SalesPlaybook, FAQ, CompanyBrainService
)
from app.intelligence.preferences import ExecutionPreferences, UserPreferencesService

# ============================================================================
# EXECUTION CONTEXT MODEL
# ============================================================================

class ExecutionContext(BaseModel):
    # Company Brain
    company_profile: CompanyProfile = Field(default_factory=CompanyProfile)
    products: List[Product] = Field(default_factory=list)
    icps: List[ICP] = Field(default_factory=list)
    objections: List[Objection] = Field(default_factory=list)
    competitors: List[CompetitorComparison] = Field(default_factory=list)
    brand_voice: BrandVoice = Field(default_factory=BrandVoice)
    case_studies: List[CaseStudy] = Field(default_factory=list)
    sales_playbook: List[SalesPlaybook] = Field(default_factory=list)
    faqs: List[FAQ] = Field(default_factory=list)
    
    # Preferences
    preferences: ExecutionPreferences = Field(default_factory=ExecutionPreferences)
    
    # Mission and Runtime Execution parameters
    mission: Dict[str, Any] = Field(default_factory=dict)
    execution_variables: Dict[str, Any] = Field(default_factory=dict)
    
    # SHA-256 uniquely identifying context state
    context_hash: str = ""

    @model_validator(mode="after")
    def calculate_hash(self) -> "ExecutionContext":
        # Create dictionary without context_hash
        d = self.model_dump(exclude={"context_hash"})
        # Deterministic canonical serialization
        canonical_str = json.dumps(d, sort_keys=True)
        # Compute SHA-256 hash
        self.context_hash = hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()
        return self

# ============================================================================
# CONTEXT ENGINE SERVICE
# ============================================================================

class ContextEngine:
    @staticmethod
    def build_context(
        user_id: str,
        mission: Optional[Dict[str, Any]] = None,
        execution_variables: Optional[Dict[str, Any]] = None
    ) -> ExecutionContext:
        """
        Gathers Company Brain and User Preferences data, combining them
        with mission and runtime params to return the ExecutionContext.
        """
        # Fetch raw category data from CompanyBrainService
        profile_data = CompanyBrainService.get_category_data(user_id, "profile") or {}
        products_data = CompanyBrainService.get_category_data(user_id, "products") or []
        icps_data = CompanyBrainService.get_category_data(user_id, "icps") or []
        objections_data = CompanyBrainService.get_category_data(user_id, "objections") or []
        competitors_data = CompanyBrainService.get_category_data(user_id, "competitors") or []
        brand_voice_data = CompanyBrainService.get_category_data(user_id, "brand_voice") or {}
        case_studies_data = CompanyBrainService.get_category_data(user_id, "case_studies") or []
        sales_playbook_data = CompanyBrainService.get_category_data(user_id, "sales_playbook") or []
        faqs_data = CompanyBrainService.get_category_data(user_id, "faqs") or []
        
        # Load user execution preferences
        exec_prefs = UserPreferencesService.get_execution_preferences(user_id)
        
        return ExecutionContext(
            company_profile=CompanyProfile(**profile_data) if isinstance(profile_data, dict) else CompanyProfile(),
            products=[Product(**p) for p in products_data] if isinstance(products_data, list) else [],
            icps=[ICP(**i) for i in icps_data] if isinstance(icps_data, list) else [],
            objections=[Objection(**o) for o in objections_data] if isinstance(objections_data, list) else [],
            competitors=[CompetitorComparison(**c) for c in competitors_data] if isinstance(competitors_data, list) else [],
            brand_voice=BrandVoice(**brand_voice_data) if isinstance(brand_voice_data, dict) else BrandVoice(),
            case_studies=[CaseStudy(**cs) for cs in case_studies_data] if isinstance(case_studies_data, list) else [],
            sales_playbook=[SalesPlaybook(**sp) for sp in sales_playbook_data] if isinstance(sales_playbook_data, list) else [],
            faqs=[FAQ(**f) for f in faqs_data] if isinstance(faqs_data, list) else [],
            preferences=exec_prefs,
            mission=mission or {},
            execution_variables=execution_variables or {}
        )
