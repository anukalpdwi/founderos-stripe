"""
Registry — Dynamic Capability & Skill Registries

CapabilityRegistry: Runtime registration and discovery of high-level tasks.
SkillRegistry: Metadata-scanning discovery of modular executables under skills/.
"""

import os
import logging
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field

logger = logging.getLogger("registry")

# Path to the skills directory
SKILLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills")

# ============================================================================
# CAPABILITY DEFINITION
# ============================================================================

class CapabilityDefinition(BaseModel):
    id: str
    name: str
    description: str = ""
    tags: List[str] = Field(default_factory=list)
    input_schema: Dict[str, Any] = Field(default_factory=dict)
    output_schema: Dict[str, Any] = Field(default_factory=dict)
    default_models: List[str] = Field(default_factory=list)
    cost_tier: str = "medium"  # low | medium | high
    estimated_latency_ms: int = 5000
    fallback_capabilities: List[str] = Field(default_factory=list)
    version: str = "1.0.0"

# ============================================================================
# SKILL DEFINITION
# ============================================================================

class SkillDefinition(BaseModel):
    category: str
    name: str
    description: str = ""
    inputs: Dict[str, Any] = Field(default_factory=dict)
    outputs: Dict[str, Any] = Field(default_factory=dict)
    models: List[str] = Field(default_factory=list)
    cost: str = "low"
    runtime: str = "python"
    version: str = "1.0.0"
    author: str = ""
    scripts: List[str] = Field(default_factory=list)

# ============================================================================
# CAPABILITY REGISTRY (Dynamic)
# ============================================================================

class CapabilityRegistry:
    """
    Dynamic registry for capabilities. Supports runtime registration,
    unregistration, and rich querying (by input, output, tag, cost).
    """

    def __init__(self) -> None:
        self._capabilities: Dict[str, CapabilityDefinition] = {}

    def register(self, capability: CapabilityDefinition) -> None:
        """Register a capability at runtime."""
        self._capabilities[capability.id] = capability
        logger.info(f"📦 Capability registered: {capability.id} v{capability.version}")

    def unregister(self, capability_id: str) -> bool:
        """Unregister a capability by ID."""
        if capability_id in self._capabilities:
            del self._capabilities[capability_id]
            logger.info(f"🗑️ Capability unregistered: {capability_id}")
            return True
        return False

    def get_capability(self, capability_id: str) -> Optional[CapabilityDefinition]:
        """Get a specific capability by ID."""
        return self._capabilities.get(capability_id)

    def list_capabilities(self) -> List[CapabilityDefinition]:
        """List all registered capabilities."""
        return list(self._capabilities.values())

    def find_by_tag(self, tag: str) -> List[CapabilityDefinition]:
        """Find capabilities matching a tag."""
        return [c for c in self._capabilities.values() if tag in c.tags]

    def find_by_input(self, input_key: str) -> List[CapabilityDefinition]:
        """Find capabilities that accept a specific input key."""
        return [c for c in self._capabilities.values() if input_key in c.input_schema]

    def find_by_output(self, output_key: str) -> List[CapabilityDefinition]:
        """Find capabilities that produce a specific output key."""
        return [c for c in self._capabilities.values() if output_key in c.output_schema]

    def estimate_cost(self, capability_id: str) -> str:
        """Return the cost tier for a capability."""
        cap = self._capabilities.get(capability_id)
        return cap.cost_tier if cap else "unknown"

    def estimate_runtime(self, capability_id: str) -> int:
        """Return estimated latency in ms for a capability."""
        cap = self._capabilities.get(capability_id)
        return cap.estimated_latency_ms if cap else -1

# ============================================================================
# SKILL REGISTRY (Metadata Scanner)
# ============================================================================

def _parse_yaml_frontmatter(content: str) -> dict:
    """Extract YAML frontmatter fields from a SKILL.md file."""
    metadata = {}
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            frontmatter = parts[1].strip()
            for line in frontmatter.split("\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    key = k.strip()
                    val = v.strip()
                    # Handle list values (comma-separated) for specific list fields
                    if key in ["models", "tags", "categories", "scripts"] and "," in val:
                        metadata[key] = [item.strip() for item in val.split(",")]
                    else:
                        metadata[key] = val
    return metadata


class SkillRegistry:
    """
    Scans the skills/ directory for SKILL.md frontmatter metadata.
    Exposes versioned skill definitions with inputs, outputs, models, cost, and runtime.
    """

    def __init__(self, skills_dir: Optional[str] = None) -> None:
        self._skills_dir = skills_dir or SKILLS_DIR
        self._skills: Dict[str, SkillDefinition] = {}

    def scan(self) -> List[SkillDefinition]:
        """Scan the skills directory and populate the registry."""
        self._skills.clear()

        if not os.path.exists(self._skills_dir):
            logger.warning(f"Skills directory not found: {self._skills_dir}")
            return []

        for category in os.listdir(self._skills_dir):
            cat_path = os.path.join(self._skills_dir, category)
            if not os.path.isdir(cat_path):
                continue

            for skill_name in os.listdir(cat_path):
                skill_folder = os.path.join(cat_path, skill_name)
                skill_md_path = os.path.join(skill_folder, "SKILL.md")

                if not os.path.isfile(skill_md_path):
                    continue

                try:
                    with open(skill_md_path, "r", encoding="utf-8") as f:
                        content = f.read()

                    meta = _parse_yaml_frontmatter(content)

                    # Discover scripts in the scripts/ subdirectory
                    scripts_dir = os.path.join(skill_folder, "scripts")
                    scripts = []
                    if os.path.isdir(scripts_dir):
                        scripts = [f for f in os.listdir(scripts_dir) if f.endswith(".py")]

                    skill_def = SkillDefinition(
                        category=category,
                        name=skill_name,
                        description=meta.get("description", ""),
                        inputs=meta.get("inputs", {}),
                        outputs=meta.get("outputs", {}),
                        models=meta.get("models", []) if isinstance(meta.get("models"), list) else [meta.get("models", "")],
                        cost=meta.get("cost", "low"),
                        runtime=meta.get("runtime", "python"),
                        version=meta.get("version", "1.0.0"),
                        author=meta.get("author", ""),
                        scripts=scripts,
                    )
                    key = f"{category}/{skill_name}"
                    self._skills[key] = skill_def
                    logger.debug(f"🔧 Skill discovered: {key} v{skill_def.version}")
                except Exception as e:
                    logger.warning(f"Failed to parse skill {category}/{skill_name}: {e}")

        logger.info(f"🔧 SkillRegistry: {len(self._skills)} skills discovered")
        return list(self._skills.values())

    def get_skill(self, category: str, name: str) -> Optional[SkillDefinition]:
        """Get a specific skill by category/name."""
        return self._skills.get(f"{category}/{name}")

    def list_skills(self) -> List[SkillDefinition]:
        """List all discovered skills."""
        return list(self._skills.values())

    def find_by_category(self, category: str) -> List[SkillDefinition]:
        """Find all skills under a specific category."""
        return [s for s in self._skills.values() if s.category == category]

# ============================================================================
# SINGLETON INSTANCES
# ============================================================================

# Global capability registry instance
capability_registry = CapabilityRegistry()

# Global skill registry instance (call .scan() at startup)
skill_registry = SkillRegistry()
