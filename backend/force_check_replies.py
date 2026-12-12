import asyncio
import os
import sys
from dotenv import load_dotenv

load_dotenv()
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.db.database import get_db_connection
from app.services.email_sender import check_for_reply
from app.services.email_outreach_service import Mem0
from app.agents.reply_parser_agent import ReplyParserAgent

def force_check():
    print("Forcing reply checks for all pending prospects...")
    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM outreach_semantic_memory WHERE kanban_stage != 'Replied'").fetchall()
    
    if not rows:
        print("No pending prospects found in the CRM.")
        return

    for r in rows:
        prospect = dict(r)
        user_id = prospect["user_id"]
        prospect_email = prospect["prospect_email"]
        
        reply_snippet = check_for_reply(user_id, prospect_email)
        if reply_snippet:
            print(f"Reply found for {prospect_email}!")
            person_name = prospect.get("person_name", "Prospect")
            analysis = ReplyParserAgent.parse_reply(person_name, reply_snippet)
            
            Mem0.log_episodic_event(
                user_id, 
                prospect_email, 
                f"Received Reply: {analysis.category}", 
                {
                    "note": "Prospect replied.", 
                    "snippet": reply_snippet,
                    "analysis": analysis.model_dump()
                }
            )
            Mem0.update_relationship_state(
                user_id=user_id,
                prospect_email=prospect_email,
                state=analysis.suggested_action,
                next_action=None,
                wake_at=None,
                kanban_stage="Replied"
            )
            print(f"-> Parsed Intent: {analysis.category}")
            print(f"-> Suggested Action: {analysis.suggested_action}")
            print("-> Moved to 'Replied' CRM stage.\n")
        else:
            print(f"No reply yet from {prospect_email}.")
            
    conn.close()
    print("Done checking replies.")

if __name__ == "__main__":
    force_check()
