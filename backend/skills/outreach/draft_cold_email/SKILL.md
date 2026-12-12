---
name: draft_cold_email
description: Drafts highly personalized cold emails to prospects. Uses HAPPA sales framework.
---

# Cold Email Drafting Skill

## Purpose

This skill encapsulates the procedural memory for drafting a personalized cold email to a prospect, utilizing the HAPPA (Hook, Authority, Problem, Pitch, Ask) framework.

## SOP (Standard Operating Procedure)

1. **Understand Context**: Read the prospect's background, relationship state, and campaign goal.
2. **Generate Hooks**: Run the `generate_hooks.py` script to create 3 distinct hooks based on the prospect's recent activity.
3. **Select Hook**: Choose the hook that resonates most strongly with the campaign goal.
4. **Draft Email**: Write the email integrating the hook, establishing authority, highlighting the problem they likely face, pitching the FounderOS solution, and concluding with a clear, low-friction ask.

## Executable Scripts

- `generate_hooks.py`: Generates engaging opening hooks given a prospect's name and role.
  - Arguments: `person_name` (str), `role` (str), `company_name` (str), `context` (str)
