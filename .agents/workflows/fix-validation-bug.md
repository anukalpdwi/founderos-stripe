---
name: fix-validation-bug
description: Fix a Pydantic validation error or ProspectResearch crash
trigger: /fix-validation
---

# Workflow: Fix Validation Bug

Run this workflow whenever you see a Pydantic validation error in FounderOS-AI.

## Steps

1. Read the error message carefully — note which model and which field
2. Load skill: lead-gen-agent (for ProspectResearch issues)
3. Check if safe_prospect_from_dict() is being used — if not, that's the fix
4. Check the specific field validator in ProspectResearch — does it handle None?
5. Add mode="before" validator if missing
6. Run tests: pytest backend/tests/test_lead_gen.py -v
7. Verify the exact crash scenario from the error message is now handled
