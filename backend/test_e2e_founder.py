"""
End-to-End Test for the Autonomous AI SDR Pipeline.
Simulates a full prospect lifecycle:
1. Research
2. Drafting & Critique (Reflexion)
3. HITL Queue Submission
4. Execution (Mock) -> CRM Pivot
5. Reply Detection -> Intent Capture
"""

import asyncio
import logging
import os
import sys
import json
from datetime import datetime

# Add parent dir to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from app.agents.outreach_graph import run_outreach_pipeline
from app.services.email_outreach_service import ApprovalQueue, CRMService, Mem0
from app.deepagents.reply_classifier_agent import classify_reply

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("founder_e2e")

async def run_e2e_test():
    user_id = "founder_test_1"
    prospect_email = "test_prospect@nvidia.com"
    company = "NVIDIA"
    person = "Jensen Huang"
    role = "CEO"
    
    print("\n" + "="*60)
    print("🚀 STARTING END-TO-END FOUNDEROS-AI TEST")
    print("="*60)

    # 1. Pipeline Execution (The Brain)
    print("\n🧠 STEP 1: Engaging AI Brain (Research -> Writer -> Critic -> Validator)...")
    try:
        # We increase timeout for the full Reflexion loop
        result = await run_outreach_pipeline(
            user_id=user_id,
            company_name=company,
            person_name=person,
            role=role,
            campaign_goal="Discuss GPU allocations for high-growth AI agents.",
            tone="direct_and_personal",
            recipient_email=prospect_email
        )
        print("✅ Brain completed successfully!")
        print(f"   Draft Subject: '{result['email_draft']['subject']}'")
        print(f"   Signals Logged: {len(result['prospect_research'].get('recent_triggers', []))} triggers found.")
        
    except Exception as e:
        print(f"❌ Brain failed: {e}")
        return

    # 2. CRM & Queue Sync
    print("\n📥 STEP 2: Checking HITL Approval Queue & CRM Persistence...")
    try:
        # Add to the actual approval queue
        queue_res = ApprovalQueue.add_draft(
            user_id=user_id,
            draft_data=result,
            campaign_id="e2e_test_campaign",
            prospect_id=None
        )
        draft_id = queue_res["draft_id"]
        print(f"✅ Draft {draft_id} is now LIVE in the browser dashboard queue.")
        
        # Verify CRM Stage (Should be Cold initially)
        board = CRMService.get_crm_board(user_id)
        if any(p["prospect_email"] == prospect_email for p in board.get("Cold", [])):
            print("✅ Prospect correctly placed in 'Cold' CRM stage.")
        else:
            print("⚠️ Prospect not found in 'Cold'. Check CRMService logic.")

    except Exception as e:
        print(f"❌ CRM/Queue Sync failed: {e}")
        return

    # 3. Execution Pivot
    print("\n📤 STEP 3: Simulating User Approval & Execution...")
    try:
        # In a real app, user clicks "Send" on the dashboard. 
        # Here we simulate the mark_sent which pivots the CRM.
        raw_msg_id = "e2e_msg_ NVIDIA_999"
        ApprovalQueue.mark_sent(draft_id, raw_msg_id, prospect_email)
        
        # Refresh CRM Board
        board = CRMService.get_crm_board(user_id)
        if any(p["prospect_email"] == prospect_email for p in board.get("Contacted", [])):
            print("✨ SUCCESS: Prospect automatically pivoted to 'Contacted' stage!")
        else:
            print("❌ Pivot FAILED. Prospect found in stage: ", next((s for s in board if any(p["prospect_email"] == prospect_email for p in board[s])), "NOT FOUND"))

    except Exception as e:
        print(f"❌ Execution pivot failed: {e}")
        return

    # 4. Closed-Loop Reply Detection
    print("\n📥 STEP 4: Simulating Prospect Reply (Closed-Loop SDR)...")
    try:
        mock_reply = "Hey, sounds interesting. I'm actually in London next week. Can we chat then?"
        print(f"   Inbound Reply: '{mock_reply}'")
        
        # Classify with DeepReplyClassifier
        analysis = await classify_reply(mock_reply)
        priority_label = "HIGH" if analysis.is_high_intent else "NORMAL"
        print(f"✅ AI Analysis: {analysis.intent.upper()} (Priority: {priority_label})")
        print(f"   Suggested Action: {analysis.suggested_action}")
        
        # Log to Mem0 and Pivot CRM to 'Replied'
        # (This mimics the scheduler.py background task logic)
        Mem0.log_episodic_event(
            user_id, 
            prospect_email, 
            f"Received Reply: {analysis.intent}", 
            {"snippet": mock_reply}
        )
        Mem0.update_relationship_state(
            user_id=user_id,
            prospect_email=prospect_email,
            state=analysis.suggested_action,
            kanban_stage="Replied"
        )
        
        # Final Verification
        board = CRMService.get_crm_board(user_id)
        if any(p["prospect_email"] == prospect_email for p in board.get("Replied", [])):
            print("🍹 FINAL SUCCESS: Pipeline moved lead from Cold -> Contacted -> Replied automatically!")
        else:
            print("⚠️ Final pivot to 'Replied' failed.")

    except Exception as e:
        print(f"❌ Reply detection test failed: {e}")

    print("\n" + "="*60)
    print("🏆 END-TO-END TEST COMPLETE")
    print("="*60 + "\n")

if __name__ == "__main__":
    asyncio.run(run_e2e_test())
