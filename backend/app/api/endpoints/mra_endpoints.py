from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import logging
import uuid
import json
import asyncio
from datetime import datetime

logger = logging.getLogger(__name__)

router = APIRouter()

# =============================================================================
# REQUEST/RESPONSE MODELS
# =============================================================================

class PlanRequest(BaseModel):
    user_id: str
    goal: str
    context: Optional[Dict[str, Any]] = None

class PlanResponse(BaseModel):
    mission_id: str
    execution_id: str
    execution_mode: str
    execution_plan: Dict[str, Any]
    mission_brief: Dict[str, Any]

class StartRequest(BaseModel):
    user_id: str
    execution_plan: Optional[Dict[str, Any]] = None  # Edited plan

# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/missions/plan", response_model=PlanResponse)
async def plan_mission(request: PlanRequest):
    """
    Passes goal to Intent Engine -> Planner -> returns Execution DAG.
    Saves Mission and initial Execution records.
    """
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        
        mission_id = str(uuid.uuid4())
        execution_id = str(uuid.uuid4())
        
        # 1. Store Mission
        conn.execute(
            """INSERT INTO missions (id, user_id, title, goal, mission_context)
               VALUES (?, ?, ?, ?, ?)""",
            (mission_id, request.user_id, request.goal[:50], request.goal, json.dumps(request.context or {}))
        )
        
        # 2. Generate Capability DAG (Mocked for Phase 1 Foundation)
        # In a real system, the Planner object uses LLMs to generate this based on Capability Registry
        dag = {
            "nodes": [
                {"id": "research", "name": "Finding Companies", "capability": "find_companies"},
                {"id": "enrich", "name": "Finding Emails", "capability": "find_emails", "dependencies": ["research"]},
                {"id": "write", "name": "Writing Outreach", "capability": "write_outreach", "dependencies": ["enrich"]},
                {"id": "review", "name": "Review", "capability": "review", "dependencies": ["write"]}
            ]
        }
        
        # 3. Store Execution (Planning state)
        conn.execute(
            """INSERT INTO executions (id, mission_id, status, execution_plan)
               VALUES (?, ?, ?, ?)""",
            (execution_id, mission_id, "planning", json.dumps(dag))
        )
        conn.commit()
        conn.close()
        
        # 4. Construct Mission Brief for UI
        brief = {
            "goal": request.goal,
            "estimated_time": "2 minutes",
            "resources": {"agents": 3, "credits": "~150"},
            "outputs": ["Lead List", "Campaign", "Research Report"]
        }
        
        return {
            "mission_id": mission_id,
            "execution_id": execution_id,
            "execution_mode": "review_first", # Auto Execute | Review First | Approval Required
            "execution_plan": dag,
            "mission_brief": brief
        }
    except Exception as e:
        logger.error(f"Failed to plan mission: {e}")
        raise HTTPException(status_code=500, detail=str(e))

async def _stream_execution(execution_id: str, plan: Dict[str, Any]):
    """Simulates the Task Scheduler executing the DAG and emitting events."""
    try:
        from app.db.database import get_db_connection
        
        # 1. Mark Running
        conn = get_db_connection()
        conn.execute("UPDATE executions SET status = 'running' WHERE id = ?", (execution_id,))
        conn.commit()
        
        nodes = plan.get("nodes", [])
        
        for node in nodes:
            # Emit TaskStarted
            event_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO mission_events (id, execution_id, event_type, node_name, payload) VALUES (?, ?, ?, ?, ?)",
                (event_id, execution_id, "TaskStarted", node["name"], json.dumps({"status": "running"}))
            )
            conn.commit()
            yield json.dumps({"type": "TaskStarted", "node_name": node["name"]}) + "\n"
            
            # Simulate work
            await asyncio.sleep(2)
            
            # Emit TaskProgress / TaskCompleted
            event_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO mission_events (id, execution_id, event_type, node_name, payload) VALUES (?, ?, ?, ?, ?)",
                (event_id, execution_id, "TaskCompleted", node["name"], json.dumps({"status": "success"}))
            )
            conn.commit()
            yield json.dumps({"type": "TaskCompleted", "node_name": node["name"]}) + "\n"
        
        # Mark Completed
        conn.execute("UPDATE executions SET status = 'completed', completed_at = ? WHERE id = ?", (datetime.utcnow(), execution_id))
        
        # Phase 1B: Tie execution DAG to Lead Gen / Draft Artifacts
        # 1. Get user_id
        row = conn.execute("SELECT m.user_id FROM executions e JOIN missions m ON e.mission_id = m.id WHERE e.id = ?", (execution_id,)).fetchone()
        user_id = row["user_id"] if row else "unknown_user"
        
        # 2. Insert mock Draft
        draft_id = str(uuid.uuid4())
        draft_subject = "Your work at " + str(uuid.uuid4())[:4]
        conn.execute(
            """INSERT INTO outreach_email_drafts 
               (id, user_id, subject, body, status, prospect_research, personalization_hooks, critic_score, critic_verdict) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (draft_id, user_id, draft_subject, "Hi there,\n\nI noticed your recent work in AI. We have a tool that can help you automate workflows.\n\nBest,\nJarvis", 
             "pending_review", json.dumps({"summary": "Senior engineer active in AI space", "recent_funding": "Series A"}), 
             json.dumps(["Saw your post on AI workflows."]), 0.15, "Good tone, highly personalized.")
        )
        
        # 3. Insert Artifact referencing the Execution DAG
        artifact_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO artifacts (id, execution_id, type, name, payload) 
               VALUES (?, ?, ?, ?, ?)""",
            (artifact_id, execution_id, "outreach_draft", "Generated Email Draft", json.dumps({"draft_id": draft_id}))
        )
        
        conn.commit()
        conn.close()
        
        yield json.dumps({"type": "ExecutionCompleted", "mission_outcome": {
            "status": "completed",
            "duration": "1m 48s",
            "artifacts": ["Generated Email Draft", "Lead List"],
            "issues": []
        }}) + "\n"
        
    except Exception as e:
        logger.error(f"Stream error: {e}")
        yield json.dumps({"type": "ExecutionFailed", "error": str(e)}) + "\n"

@router.post("/executions/{execution_id}/start")
async def start_execution(execution_id: str, request: StartRequest):
    """
    Starts the execution of a DAG and returns a StreamingResponse of NDJSON events.
    If execution_plan is provided, it clones and overrides the previous plan.
    """
    try:
        from app.db.database import get_db_connection
        conn = get_db_connection()
        
        row = conn.execute("SELECT execution_plan FROM executions WHERE id = ?", (execution_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Execution not found")
        
        plan = request.execution_plan if request.execution_plan else json.loads(row["execution_plan"])
        
        # If user edited the plan, we save it (In a real system, clone V1 -> V2)
        if request.execution_plan:
            conn.execute("UPDATE executions SET execution_plan = ? WHERE id = ?", (json.dumps(plan), execution_id))
            conn.commit()
            
        conn.close()
        
        return StreamingResponse(
            _stream_execution(execution_id, plan),
            media_type="application/x-ndjson"
        )
    except Exception as e:
        logger.error(f"Failed to start execution: {e}")
        raise HTTPException(status_code=500, detail=str(e))
