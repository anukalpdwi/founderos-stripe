"""
Phase 2A Intelligence Foundation — Comprehensive Test Suite

Exit Criteria Tests:
1. Company Brain CRUD (Store, Retrieve, Update, Delete)
2. Context Engine hash validation (context_hash changes on brain update)
3. Model Router failover (Gemini cooldown -> next provider selected)
4. Prompt Composer formatting (same context produces valid MD, XML, JSON)
5. Dynamic Capability Registry (register, discover, query)
6. Planner Cache invalidation (context change -> cache miss -> new plan)
"""

import os
import sys
import json
import hashlib
import unittest
from unittest.mock import patch

# Add backend to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.intelligence.company_brain import (
    CompanyBrainService, CompanyProfile, Product, ICP,
    Objection, CompetitorComparison, BrandVoice, CaseStudy,
    SalesPlaybook, FAQ
)
from app.intelligence.preferences import (
    UserPreferencesService, UserPreferences,
    UIPreferences, ExecutionPreferences
)
from app.intelligence.context_engine import ContextEngine, ExecutionContext
from app.intelligence.prompt_composer import PromptComposer
from app.intelligence.prompt_templates import PromptTemplate, DEFAULT_TEMPLATES
from app.intelligence.registry import (
    CapabilityRegistry, CapabilityDefinition,
    SkillRegistry, SkillDefinition
)
from app.intelligence.planner_cache import PlannerCache, CacheKey, ExecutionPlan
from app.intelligence.model_router import ModelRouterService, ModelSelection


TEST_USER_ID = "test_phase2a_user"


class TestCompanyBrainCRUD(unittest.TestCase):
    """Test 1: Company Brain Store -> Retrieve -> Update -> Delete"""

    def setUp(self):
        """Clean up test data before each test."""
        for category in ["profile", "products", "objections", "competitors", "brand_voice"]:
            CompanyBrainService.delete_category_data(TEST_USER_ID, category)

    def test_save_and_retrieve_profile(self):
        """Save a CompanyProfile and retrieve it."""
        profile_data = {
            "name": "FounderOS",
            "mission": "AI operating system for founders",
            "vision": "Every founder has an AI co-founder",
            "industry": "SaaS",
            "revenue_stage": "pre-seed"
        }
        CompanyBrainService.save_category_data(TEST_USER_ID, "profile", profile_data)
        retrieved = CompanyBrainService.get_category_data(TEST_USER_ID, "profile")

        self.assertEqual(retrieved["name"], "FounderOS")
        self.assertEqual(retrieved["mission"], "AI operating system for founders")

    def test_save_and_retrieve_products(self):
        """Save a list of Products and retrieve them."""
        products_data = [
            {"name": "Jarvis", "description": "AI co-founder agent", "pricing": "$99/mo", "value_prop": "Runs your startup"},
            {"name": "LeadGen", "description": "Automated lead finder", "pricing": "$49/mo", "value_prop": "Finds leads while you sleep"}
        ]
        CompanyBrainService.save_category_data(TEST_USER_ID, "products", products_data)
        retrieved = CompanyBrainService.get_category_data(TEST_USER_ID, "products")

        self.assertEqual(len(retrieved), 2)
        self.assertEqual(retrieved[0]["name"], "Jarvis")
        self.assertEqual(retrieved[1]["pricing"], "$49/mo")

    def test_save_objections_and_competitors(self):
        """Save Objections and CompetitorComparisons."""
        objections = [
            {"objection": "Too expensive", "response": "ROI pays for itself in 2 weeks"},
            {"objection": "Already have a CRM", "response": "FounderOS replaces 5 tools, not just CRM"}
        ]
        competitors = [
            {
                "competitor_name": "Clay",
                "our_advantages": ["Full AI agent, not just data enrichment", "Integrated outreach"],
                "our_disadvantages": ["Smaller data sources"]
            }
        ]
        CompanyBrainService.save_category_data(TEST_USER_ID, "objections", objections)
        CompanyBrainService.save_category_data(TEST_USER_ID, "competitors", competitors)

        obj_result = CompanyBrainService.get_category_data(TEST_USER_ID, "objections")
        comp_result = CompanyBrainService.get_category_data(TEST_USER_ID, "competitors")

        self.assertEqual(len(obj_result), 2)
        self.assertEqual(comp_result[0]["competitor_name"], "Clay")

    def test_update_category(self):
        """Update a category and verify the new value is stored."""
        CompanyBrainService.save_category_data(TEST_USER_ID, "brand_voice", {
            "tone": "casual", "style_guidelines": ["Be fun"], "forbidden_words": ["synergy"]
        })
        CompanyBrainService.save_category_data(TEST_USER_ID, "brand_voice", {
            "tone": "professional", "style_guidelines": ["Be precise", "Be concise"], "forbidden_words": []
        })
        result = CompanyBrainService.get_category_data(TEST_USER_ID, "brand_voice")
        self.assertEqual(result["tone"], "professional")
        self.assertEqual(len(result["style_guidelines"]), 2)

    def test_delete_category(self):
        """Delete a category and verify it returns empty defaults."""
        CompanyBrainService.save_category_data(TEST_USER_ID, "profile", {
            "name": "TestCo", "mission": "Testing", "vision": "", "industry": "", "revenue_stage": ""
        })
        deleted = CompanyBrainService.delete_category_data(TEST_USER_ID, "profile")
        self.assertTrue(deleted)

        result = CompanyBrainService.get_category_data(TEST_USER_ID, "profile")
        self.assertEqual(result["name"], "")  # Should return default empty profile

    def test_get_all_data(self):
        """Verify get_all_data returns all 9 categories."""
        all_data = CompanyBrainService.get_all_data(TEST_USER_ID)
        self.assertIn("profile", all_data)
        self.assertIn("products", all_data)
        self.assertIn("icps", all_data)
        self.assertIn("objections", all_data)
        self.assertIn("competitors", all_data)
        self.assertIn("brand_voice", all_data)
        self.assertIn("case_studies", all_data)
        self.assertIn("sales_playbook", all_data)
        self.assertIn("faqs", all_data)

    def tearDown(self):
        """Clean up test data after each test."""
        for category in ["profile", "products", "objections", "competitors", "brand_voice"]:
            CompanyBrainService.delete_category_data(TEST_USER_ID, category)


class TestUserPreferences(unittest.TestCase):
    """Test User Preferences with UI/Execution split."""

    def test_defaults(self):
        """Verify default preferences are returned for unknown users."""
        prefs = UserPreferencesService.get_preferences("nonexistent_user_xyz")
        self.assertEqual(prefs.ui.theme, "dark")
        self.assertEqual(prefs.execution.review_before_send, True)
        self.assertEqual(prefs.execution.preferred_model, "gemini-2-flash")

    def test_save_and_retrieve(self):
        """Save preferences and retrieve them."""
        prefs = UserPreferences(
            ui=UIPreferences(theme="light", sidebar="collapsed"),
            execution=ExecutionPreferences(
                review_before_send=False,
                preferred_model="claude-3-5-sonnet",
                temperature=0.7,
                tone="friendly",
                verbosity="detailed"
            )
        )
        UserPreferencesService.save_preferences(TEST_USER_ID, prefs)
        result = UserPreferencesService.get_preferences(TEST_USER_ID)

        self.assertEqual(result.ui.theme, "light")
        self.assertEqual(result.execution.preferred_model, "claude-3-5-sonnet")
        self.assertEqual(result.execution.temperature, 0.7)
        self.assertEqual(result.execution.tone, "friendly")


class TestContextEngineHash(unittest.TestCase):
    """Test 2: Context hash changes when Company Brain is updated."""

    def setUp(self):
        for cat in ["profile", "brand_voice"]:
            CompanyBrainService.delete_category_data(TEST_USER_ID, cat)

    def test_hash_changes_on_brain_update(self):
        """Update brand voice and verify context_hash changes."""
        CompanyBrainService.save_category_data(TEST_USER_ID, "brand_voice", {
            "tone": "casual", "style_guidelines": [], "forbidden_words": []
        })
        ctx1 = ContextEngine.build_context(TEST_USER_ID)
        hash1 = ctx1.context_hash

        CompanyBrainService.save_category_data(TEST_USER_ID, "brand_voice", {
            "tone": "professional", "style_guidelines": ["Be precise"], "forbidden_words": []
        })
        ctx2 = ContextEngine.build_context(TEST_USER_ID)
        hash2 = ctx2.context_hash

        self.assertNotEqual(hash1, hash2)
        self.assertEqual(len(hash1), 64)  # SHA-256 produces 64 hex chars
        self.assertEqual(len(hash2), 64)

    def test_identical_context_produces_same_hash(self):
        """Same context should always produce the same hash (deterministic)."""
        CompanyBrainService.save_category_data(TEST_USER_ID, "profile", {
            "name": "TestCo", "mission": "Test", "vision": "", "industry": "", "revenue_stage": ""
        })
        ctx1 = ContextEngine.build_context(TEST_USER_ID)
        ctx2 = ContextEngine.build_context(TEST_USER_ID)
        self.assertEqual(ctx1.context_hash, ctx2.context_hash)

    def tearDown(self):
        for cat in ["profile", "brand_voice"]:
            CompanyBrainService.delete_category_data(TEST_USER_ID, cat)


class TestModelRouterFailover(unittest.TestCase):
    """Test 3: Model Router selects next provider when Gemini is in cooldown."""

    def test_gemini_cooldown_triggers_failover(self):
        """When Google is in cooldown, router should select the next available provider."""
        # Put Google in cooldown
        ModelRouterService.mark_cooldown("google", minutes=5)

        # Mock: make Anthropic key available so failover has somewhere to go
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key-mock"}):
            selection = ModelRouterService.select_model(task="email_drafting")

            # Should NOT be google
            self.assertNotEqual(selection.provider, "google")
            self.assertIsInstance(selection, ModelSelection)
            self.assertTrue(len(selection.model_id) > 0)

        # Reset cooldown
        from app.intelligence.model_router import _PROVIDER_STATUS
        _PROVIDER_STATUS["google"]["available"] = True
        _PROVIDER_STATUS["google"]["cooldown_until"] = 0

    def test_model_selection_returns_structured_object(self):
        """ModelSelection should contain all required fields."""
        selection = ModelRouterService.select_model(
            task="outreach",
            temperature=0.5,
            reasoning_level="high"
        )
        self.assertIsInstance(selection, ModelSelection)
        self.assertEqual(selection.temperature, 0.5)
        self.assertEqual(selection.reasoning_level, "high")
        self.assertTrue(len(selection.provider) > 0)

    def test_preferred_model_honored(self):
        """User's preferred model should be selected if available."""
        selection = ModelRouterService.select_model(
            task="general",
            preferred_model="gemini-2-flash"
        )
        # If Google API key is set, should honor the preference
        if os.getenv("GOOGLE_API_KEY"):
            self.assertEqual(selection.name, "gemini-2-flash")


class TestPromptComposer(unittest.TestCase):
    """Test 4: Same ExecutionContext produces valid Markdown, XML, and JSON."""

    def setUp(self):
        self.context = ExecutionContext(
            company_profile=CompanyProfile(
                name="FounderOS",
                mission="AI co-founder for startups",
                vision="Every founder has an AI teammate",
                industry="SaaS"
            ),
            products=[Product(name="Jarvis", description="AI agent", pricing="$99/mo", value_prop="Automates ops")],
            brand_voice=BrandVoice(tone="professional", style_guidelines=["Be concise"]),
            objections=[Objection(objection="Too expensive", response="Saves 20hrs/week")],
            competitors=[CompetitorComparison(competitor_name="Clay", our_advantages=["Full automation"])],
        )
        self.template = PromptTemplate(
            id="test",
            version="1.0.0",
            purpose="Testing",
            template="Write a great email."
        )

    def test_markdown_format(self):
        """Google/Gemini should produce Markdown output."""
        prompt = PromptComposer.compose("google", "gemini-2.0-flash", self.context, self.template)
        self.assertIn("# Company: FounderOS", prompt)
        self.assertIn("**Mission:**", prompt)
        self.assertIn("Jarvis", prompt)

    def test_xml_format(self):
        """Anthropic/Claude should produce XML output."""
        prompt = PromptComposer.compose("anthropic", "claude-3-5-sonnet", self.context, self.template)
        self.assertIn("<context>", prompt)
        self.assertIn("<company", prompt)
        self.assertIn("</context>", prompt)
        self.assertIn("<instructions", prompt)

    def test_json_format(self):
        """OpenAI should produce valid JSON output."""
        prompt = PromptComposer.compose("openai", "gpt-4", self.context, self.template)
        parsed = json.loads(prompt)
        self.assertIn("context", parsed)
        self.assertIn("instructions", parsed)
        self.assertEqual(parsed["context"]["company"]["name"], "FounderOS")

    def test_no_duplicates_in_prompt(self):
        """Company brain + preferences should appear once, not duplicated."""
        prompt = PromptComposer.compose("google", "gemini-2.0-flash", self.context, self.template)
        self.assertEqual(prompt.count("# Company: FounderOS"), 1)
        self.assertEqual(prompt.count("## Brand Voice"), 1)


class TestCapabilityRegistry(unittest.TestCase):
    """Test 5: Dynamic registration, discovery, and validation."""

    def setUp(self):
        self.registry = CapabilityRegistry()

    def test_register_and_list(self):
        """Register a capability and list it."""
        cap = CapabilityDefinition(
            id="lead_generation",
            name="Lead Generation",
            description="Find and qualify leads",
            tags=["sales", "outreach"],
            input_schema={"query": "string", "count": "int"},
            output_schema={"leads": "list"},
            cost_tier="medium",
            estimated_latency_ms=8000,
            version="1.0.0"
        )
        self.registry.register(cap)
        caps = self.registry.list_capabilities()
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].id, "lead_generation")

    def test_find_by_tag(self):
        """Find capabilities by tag."""
        self.registry.register(CapabilityDefinition(
            id="outreach_writing", name="Outreach Writing", tags=["sales", "email"],
            input_schema={"prospect": "dict"}, output_schema={"email_draft": "string"}
        ))
        self.registry.register(CapabilityDefinition(
            id="blog_writing", name="Blog Writing", tags=["marketing", "content"],
            input_schema={"topic": "string"}, output_schema={"article": "string"}
        ))
        sales_caps = self.registry.find_by_tag("sales")
        self.assertEqual(len(sales_caps), 1)
        self.assertEqual(sales_caps[0].id, "outreach_writing")

    def test_find_by_output(self):
        """Find capabilities by output schema key."""
        self.registry.register(CapabilityDefinition(
            id="email_gen", name="Email Gen", tags=["sales"],
            output_schema={"email_draft": "string"}
        ))
        results = self.registry.find_by_output("email_draft")
        self.assertEqual(len(results), 1)

    def test_estimate_cost_and_runtime(self):
        """Verify cost and runtime estimation."""
        self.registry.register(CapabilityDefinition(
            id="research", name="Research", cost_tier="high", estimated_latency_ms=15000
        ))
        self.assertEqual(self.registry.estimate_cost("research"), "high")
        self.assertEqual(self.registry.estimate_runtime("research"), 15000)

    def test_unregister(self):
        """Unregister a capability and verify it's gone."""
        self.registry.register(CapabilityDefinition(id="temp", name="Temporary"))
        self.assertTrue(self.registry.unregister("temp"))
        self.assertIsNone(self.registry.get_capability("temp"))

    def test_no_code_change_for_new_capability(self):
        """Adding a new capability should require zero code changes."""
        # Simulate a plugin dynamically adding a capability
        plugin_cap = CapabilityDefinition(
            id="investor_pitch",
            name="Investor Pitch Generator",
            description="Generate investor pitch decks",
            tags=["investor_relations", "fundraising"],
            input_schema={"company_data": "dict", "round": "string"},
            output_schema={"pitch_deck": "string", "talking_points": "list"},
            version="1.0.0"
        )
        self.registry.register(plugin_cap)
        found = self.registry.get_capability("investor_pitch")
        self.assertIsNotNone(found)
        self.assertEqual(found.name, "Investor Pitch Generator")


class TestPlannerCache(unittest.TestCase):
    """Test 6: Planner cache invalidation when context changes."""

    def setUp(self):
        self.cache = PlannerCache()

    def test_cache_hit_and_miss(self):
        """Verify cache returns plan on hit and None on miss."""
        key = CacheKey(context_hash="abc123", goal_hash="goal1", capability_version="1.0.0")
        plan = ExecutionPlan(capability_id="lead_gen", model_name="gemini", provider="google", context_hash="abc123")

        self.cache.put(key, plan)
        result = self.cache.get(key)
        self.assertIsNotNone(result)
        self.assertEqual(result.capability_id, "lead_gen")

        miss_key = CacheKey(context_hash="xyz999", goal_hash="goal1", capability_version="1.0.0")
        self.assertIsNone(self.cache.get(miss_key))

    def test_context_change_invalidates_cache(self):
        """Changing context_hash should result in a cache miss."""
        key_v1 = CacheKey(context_hash="hash_v1", goal_hash="goal1", capability_version="1.0.0")
        plan = ExecutionPlan(capability_id="outreach", model_name="gemini", provider="google")

        self.cache.put(key_v1, plan)

        # Simulate Company Brain update -> new context_hash
        key_v2 = CacheKey(context_hash="hash_v2", goal_hash="goal1", capability_version="1.0.0")
        result = self.cache.get(key_v2)
        self.assertIsNone(result)  # Cache miss — new plan needed

    def test_capability_version_change_invalidates_cache(self):
        """Changing capability version should result in a cache miss."""
        key_v1 = CacheKey(context_hash="hash1", goal_hash="goal1", capability_version="1.0.0")
        self.cache.put(key_v1, ExecutionPlan(capability_id="lead_gen"))

        key_v2 = CacheKey(context_hash="hash1", goal_hash="goal1", capability_version="2.0.0")
        self.assertIsNone(self.cache.get(key_v2))

    def test_explicit_invalidation(self):
        """Explicitly invalidate a cached plan."""
        key = CacheKey(context_hash="abc", goal_hash="g1", capability_version="1.0.0")
        self.cache.put(key, ExecutionPlan(capability_id="test"))
        self.assertTrue(self.cache.invalidate(key))
        self.assertIsNone(self.cache.get(key))

    def test_cache_eviction(self):
        """Cache should evict oldest entry when at max capacity."""
        small_cache = PlannerCache(max_size=2)
        key1 = CacheKey(context_hash="a", goal_hash="g", capability_version="1")
        key2 = CacheKey(context_hash="b", goal_hash="g", capability_version="1")
        key3 = CacheKey(context_hash="c", goal_hash="g", capability_version="1")

        small_cache.put(key1, ExecutionPlan(capability_id="cap1"))
        small_cache.put(key2, ExecutionPlan(capability_id="cap2"))
        small_cache.put(key3, ExecutionPlan(capability_id="cap3"))  # Should evict key1

        self.assertIsNone(small_cache.get(key1))  # Evicted
        self.assertIsNotNone(small_cache.get(key2))
        self.assertIsNotNone(small_cache.get(key3))


class TestSkillRegistry(unittest.TestCase):
    """Test Skill Registry scans the skills directory for metadata."""

    def test_scan_finds_skills(self):
        """Verify scanner discovers skills from the backend/skills/ directory."""
        registry = SkillRegistry()
        skills = registry.scan()
        # We know there are at least 3 categories: lead_generation, outreach, research
        self.assertGreaterEqual(len(skills), 1)

    def test_skill_has_metadata(self):
        """Every discovered skill should have at minimum a name and category."""
        registry = SkillRegistry()
        registry.scan()
        for skill in registry.list_skills():
            self.assertTrue(len(skill.name) > 0)
            self.assertTrue(len(skill.category) > 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
