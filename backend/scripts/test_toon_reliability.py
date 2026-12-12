"""
Smoke test to ensure TOON conversion runs smoothly and correctly compresses output.
"""
import sys
import os
import json

# Ensure app module can be imported
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.toon_util import to_toon

def run_smoke_test():
    # 1. Test standard nested dict (e.g. prospect_research)
    prospect_research = {
        "prospect_name": "John Doe",
        "role": "CTO",
        "company_name": "TechFlow Inc",
        "recent_triggers": ["Raised Series A", "Hiring Engineers"],
        "pain_points": ["Slow deployment", "High cloud costs"]
    }

    toon_dict_output = to_toon(prospect_research, "prospect_research")
    print(f"--- Nested Dict TOON ---\n{toon_dict_output}\n")
    
    # 2. Test tabular list of dicts (e.g. episodic_history)
    episodic_history = [
        {"date": "2023-10-01", "type": "cold_email", "status": "sent", "summary": "Initial introduction sent."},
        {"date": "2023-10-04", "type": "bump_email", "status": "sent", "summary": "Quick bump checking back in."},
        {"date": "2023-10-05", "type": "reply", "status": "received", "summary": "Prospect replied asking for pricing."}
    ]

    toon_list_output = to_toon(episodic_history, "episodic_history")
    print(f"--- Tabular List TOON ---\n{toon_list_output}\n")
    
    # Comparisons:
    json_len = len(json.dumps(episodic_history, indent=2))
    toon_len = len(toon_list_output)
    
    savings = (1 - (toon_len / json_len)) * 100
    print(f"JSON Length: {json_len} chars")
    print(f"TOON Length: {toon_len} chars")
    print(f"Compression: {savings:.2f}% savings in characters (correlates with tokens).")
    
    assert "date, type, status, summary" in toon_list_output
    assert "TechFlow Inc" in toon_dict_output


if __name__ == "__main__":
    run_smoke_test()
