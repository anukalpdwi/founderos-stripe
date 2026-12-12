import pytest
from app.core.goal_parser import extract_target_from_goal


def test_extract_target_emergent_founder():
    goal = "Write a cold email to emergent founder telling him about FounderOS-AI and send him."
    target = extract_target_from_goal(goal)
    assert target["company_name"] == "Emergent"
    assert target["role"] == "Founder"
    assert target["person_name"] in ["Founder", "Emergent Founder"]
    assert "Target Company" not in target["company_name"]
    assert "Target Prospect" not in target["person_name"]


def test_extract_target_founder_of_emergent():
    goal = "Write a cold email to the founder of Emergent telling him about FounderOS-AI"
    target = extract_target_from_goal(goal)
    assert target["company_name"] == "Emergent"
    assert target["role"] == "Founder"


def test_extract_target_sarvam_ai():
    goal = "Write outreach to Vivek at Sarvam AI"
    target = extract_target_from_goal(goal)
    assert "Sarvam" in target["company_name"]
    assert "Vivek" in target["person_name"]


def test_extract_target_microsoft():
    goal = "Email Satya Nadella at Microsoft about AI developer tools"
    target = extract_target_from_goal(goal)
    assert target["company_name"] == "Microsoft"
    assert target["person_name"] == "Satya Nadella"


def test_extract_target_no_generic_fallbacks():
    target = extract_target_from_goal("")
    assert target["company_name"] != "Target Company"
    assert target["person_name"] != "Target Prospect"


def test_extract_target_person_without_company():
    goal = "Outreach to Naval ravikant, and ask them to invest on FounderOS-AI. Give Detailed brief of FounderOS-AI."
    target = extract_target_from_goal(goal)
    assert target["person_name"] == "Naval Ravikant"
    assert target["intent_type"] == "investment"
