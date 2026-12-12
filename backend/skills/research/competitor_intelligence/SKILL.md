---
description: Analyzes a competitor's domain for pricing, features, and customer sentiment from Reddit/G2.
---

# Competitor Intelligence

## Purpose

Perform deep competitive analysis on a given company domain. Gathers pricing data, recent feature launches, and customer complaints from public sources (Reddit, G2, web) and compiles a structured Markdown intelligence report.

## Standard Operating Procedure

1. Receive a company domain (e.g., `notion.so`) from the user or the Outreach Agent.
2. Execute the `scripts/analyze_competitor.py` script with the `--domain` argument.
3. The script will search the web for the company's publicly available pricing page.
4. The script will search Reddit and G2 for recent customer complaints and feature reviews.
5. The script will search for recent product launches and feature announcements.
6. All gathered data is synthesized into a structured Markdown report.
7. The report is saved to `output/{domain}_intel_report.md`.
8. Return the report content to the calling agent (e.g., Outreach Agent) for use in personalization.

## Integration with Outreach Agent

Before drafting a cold email, the Outreach Writer Agent can invoke this skill to gather competitive intelligence. This enables hyper-personalized hooks like:

- "I saw your competitor just launched X, but users on Reddit are complaining about Y..."
- "Based on public reviews, your customers seem frustrated with Z. We solve that."

## Scripts

Execute the analysis script:

```bash
python scripts/analyze_competitor.py --domain <company_domain>
```
