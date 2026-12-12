"""Full end-to-end test of the Email Outreach Agent pipeline."""
import requests
import json
import time
import sys

BASE = "http://localhost:8000/api/v1"
USER_ID = "e2e-test-user"
PASS_COUNT = 0
FAIL_COUNT = 0
ERRORS = []

def test(name, fn):
    global PASS_COUNT, FAIL_COUNT
    try:
        result = fn()
        if result:
            PASS_COUNT += 1
            print(f"  ✅ {name}")
        else:
            FAIL_COUNT += 1
            print(f"  ❌ {name}")
    except Exception as e:
        FAIL_COUNT += 1
        ERRORS.append((name, str(e)))
        print(f"  ❌ {name} — ERROR: {e}")

# ─── TEST 1: Server Health ───────────────────────────────────
print("\n🔍 TEST 1: Server Health")
def t1():
    r = requests.get("http://localhost:8000/docs", timeout=5)
    return r.status_code == 200
test("FastAPI server is accessible", t1)

# ─── TEST 2: Prospect CRUD ──────────────────────────────────
print("\n🔍 TEST 2: Prospect CRUD")
prospect_id = None

def t2_add():
    global prospect_id
    r = requests.post(f"{BASE}/outreach/prospects", json={
        "user_id": USER_ID,
        "name": "Satya Nadella",
        "company": "Microsoft",
        "role": "CEO",
        "linkedin_url": "https://linkedin.com/in/satyanadella",
        "notes": "Focus on AI and cloud"
    }, timeout=10)
    data = r.json()
    prospect_id = data.get("prospect_id")
    return r.status_code == 200 and prospect_id is not None
test("Add prospect", t2_add)

def t2_list():
    r = requests.get(f"{BASE}/outreach/prospects/{USER_ID}", timeout=5)
    data = r.json()
    return r.status_code == 200 and len(data.get("prospects", [])) > 0
test("List prospects", t2_list)

def t2_delete():
    if not prospect_id:
        return False
    r = requests.delete(f"{BASE}/outreach/prospects/{prospect_id}", timeout=5)
    return r.status_code == 200
test("Delete prospect", t2_delete)

# ─── TEST 3: Full Pipeline (generate email) ─────────────────
print("\n🔍 TEST 3: Full Pipeline — Email Generation (this takes ~15-30s)")
draft_id = None
trace_id = None

def t3_generate():
    global draft_id, trace_id
    start = time.time()
    r = requests.post(f"{BASE}/outreach/generate", json={
        "user_id": USER_ID,
        "company_name": "Stripe",
        "person_name": "Patrick Collison",
        "role": "CEO",
        "campaign_goal": "Schedule a 15-min demo of our AI-powered dev tools",
        "tone": "professional"
    }, timeout=120)
    elapsed = time.time() - start
    data = r.json()
    print(f"     Pipeline completed in {elapsed:.1f}s")
    print(f"     Response keys: {list(data.keys())}")
    
    draft = data.get("email_draft", {})
    critique = data.get("critique", {})
    verdict = data.get("final_verdict")
    
    draft_id = data.get("draft_id")
    trace_id = data.get("trace_id")
    
    print(f"     Subject: {draft.get('subject', 'N/A')}")
    print(f"     Body length: {len(draft.get('body', ''))} chars")
    print(f"     Verdict: {verdict}")
    print(f"     Hallucination score: {critique.get('hallucination_score', 'N/A')}")
    print(f"     Draft ID: {draft_id}")
    print(f"     Trace ID: {trace_id}")
    
    return (r.status_code == 200 
            and data.get("success") == True 
            and draft.get("subject") 
            and draft.get("body")
            and draft_id is not None)

test("Generate email via pipeline", t3_generate)

# ─── TEST 4: Drafts List ────────────────────────────────────
print("\n🔍 TEST 4: Drafts List")

def t4_all():
    r = requests.get(f"{BASE}/outreach/drafts/{USER_ID}", timeout=5)
    data = r.json()
    drafts = data.get("drafts", [])
    print(f"     Total drafts: {len(drafts)}")
    for d in drafts[:3]:
        print(f"       - [{d.get('status')}] {d.get('subject', 'no subject')[:60]}")
    return r.status_code == 200 and len(drafts) > 0
test("Get all drafts", t4_all)

def t4_pending():
    r = requests.get(f"{BASE}/outreach/approval-queue/{USER_ID}", timeout=5)
    data = r.json()
    pending = data.get("drafts", [])
    print(f"     Pending for review: {len(pending)}")
    return r.status_code == 200
test("Get approval queue", t4_pending)

# ─── TEST 5: HITL Actions ───────────────────────────────────
print("\n🔍 TEST 5: HITL Actions (Approve/Reject)")

def t5_approve():
    if not draft_id:
        print("     No draft_id available, skipping")
        return False
    r = requests.put(f"{BASE}/outreach/drafts/{draft_id}/approve?user_id={USER_ID}", timeout=5)
    data = r.json()
    print(f"     Result: {data}")
    return r.status_code == 200 and data.get("success") == True
test("Approve draft", t5_approve)

def t5_verify():
    r = requests.get(f"{BASE}/outreach/drafts/{USER_ID}", timeout=5)
    data = r.json()
    for d in data.get("drafts", []):
        if d.get("id") == draft_id:
            print(f"     Draft status: {d.get('status')}")
            return d.get("status") == "approved"
    return False
test("Verify draft is approved", t5_verify)

# ─── TEST 6: Traces ─────────────────────────────────────────
print("\n🔍 TEST 6: Traces (Observability)")

def t6_list():
    r = requests.get(f"{BASE}/outreach/traces/{USER_ID}", timeout=5)
    data = r.json()
    traces = data.get("traces", [])
    print(f"     Total traces: {len(traces)}")
    return r.status_code == 200
test("List traces", t6_list)

def t6_detail():
    if not trace_id:
        return False
    r = requests.get(f"{BASE}/outreach/trace/{trace_id}", timeout=5)
    data = r.json()
    steps = data.get("steps", [])
    print(f"     Trace steps: {len(steps)}")
    for s in steps:
        print(f"       - {s.get('agent_name', '?')}: {s.get('step_name', '?')} ({s.get('latency_ms', 0):.0f}ms)")
    return r.status_code == 200 and len(steps) > 0
test("Get trace detail", t6_detail)

# ─── TEST 7: Jarvis Chat → Outreach Routing ─────────────────
print("\n🔍 TEST 7: Jarvis Chat → Outreach Routing (this takes ~15-30s)")

def t7_jarvis():
    start = time.time()
    r = requests.post(f"{BASE}/jarvis/chat", json={
        "user_id": USER_ID,
        "message": "Write a cold email to the CTO of Shopify about our AI automation platform"
    }, timeout=120)
    elapsed = time.time() - start
    # Parse NDJSON response by splitting lines and loading the last non-empty line
    lines = [line.strip() for line in r.text.split("\n") if line.strip()]
    if not lines:
        raise ValueError("Empty response received from Jarvis chat")
    data = json.loads(lines[-1])
    response = data.get("response", "")
    agent = data.get("agent_used", "")
    metadata = data.get("metadata", {})
    
    print(f"     Completed in {elapsed:.1f}s")
    print(f"     Agent used: {agent}")
    print(f"     Has drafts_generated in metadata: {'drafts_generated' in metadata or 'drafts_count' in metadata}")
    print(f"     Drafts generated: {metadata.get('drafts_generated', metadata.get('drafts_count', 0))}")
    print(f"     Response preview: {response[:200]}...")
    
    return (r.status_code == 200 
            and agent == "email_outreach_agent"
            and (metadata.get("drafts_generated", 0) > 0 or metadata.get("drafts_count", 0) > 0)
            and ("subject" in response.lower() or "sdr plan" in response.lower() or "campaign" in response.lower()))
test("Jarvis routes outreach to pipeline", t7_jarvis)

# ─── RESULTS ─────────────────────────────────────────────────
print(f"\n{'='*60}")
print(f"  RESULTS: {PASS_COUNT} passed, {FAIL_COUNT} failed")
print(f"{'='*60}")

if ERRORS:
    print("\n  ERRORS:")
    for name, err in ERRORS:
        print(f"    ❌ {name}: {err}")

sys.exit(0 if FAIL_COUNT == 0 else 1)
