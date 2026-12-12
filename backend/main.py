from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import uvicorn
import os
import sys
import asyncio
from dotenv import load_dotenv
from pathlib import Path

# Fix Windows asyncio event loop policy for subprocess support (needed for Crawl4AI/Playwright)
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# Load .env from both current dir and parent dir (override=True so .env takes priority)
load_dotenv(override=True)  # Try current dir first
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)  # Then parent (root project)

# Scheduler lifecycle management
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Start the auto-posting scheduler
    from app.services.scheduler import start_scheduler
    start_scheduler()
    yield
    # Shutdown: Stop the scheduler
    from app.services.scheduler import stop_scheduler
    stop_scheduler()

app = FastAPI(
    title="FounderOS API",
    description="Backend for FounderOS AI - The Intelligent Co-Founder",
    version="0.1.0",
    lifespan=lifespan
)

# CORS Configuration
origins = ["http://localhost:3000", "http://localhost:5173", "http://127.0.0.1:3000"]
public_url = os.getenv("FOUNDEROS_PUBLIC_URL", "").rstrip("/")
if public_url.startswith("https://"):
    origins.append(public_url)
if os.getenv("ENVIRONMENT", "").lower() == "production":
    if not public_url.startswith("https://"):
        raise RuntimeError("FOUNDEROS_PUBLIC_URL must be a public HTTPS origin in production")
    origins = [public_url]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def log_requests(request, call_next):
    import time
    from pathlib import Path
    start_time = time.time()
    response = await call_next(request)
    duration = time.time() - start_time
    
    log_file = Path(__file__).resolve().parent.parent / "tmp" / "backend_requests.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(log_file, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - {request.method} {request.url.path}?{request.url.query} - {response.status_code} - {duration:.2f}s\n")
    
    return response

from app.api.endpoints import agents
from app.api.endpoints import marketing
from app.api.endpoints import accounts
from app.api.endpoints import linkedin
from app.api.endpoints import auth
from app.api.endpoints import onboarding
from app.api.endpoints import jarvis_endpoints
from app.api.endpoints import outreach
from app.api.endpoints import dashboard
from app.api.endpoints import mra_endpoints
from app.api.endpoints import company_brain
from app.api.endpoints import preferences
from app.api.endpoints import tasks_endpoints
from app.api.endpoints import billing
from app.api.endpoints import customer_revenue

app.include_router(agents.router, prefix="/api/v1/agents", tags=["agents"])
app.include_router(marketing.router, prefix="/api/v1/marketing", tags=["marketing"])
app.include_router(accounts.router, prefix="/api/v1/accounts", tags=["accounts"])
app.include_router(linkedin.router, prefix="/api/v1/linkedin", tags=["linkedin"])
app.include_router(jarvis_endpoints.router, prefix="/api/v1/jarvis", tags=["jarvis"])
app.include_router(outreach.router, prefix="/api/v1/outreach", tags=["outreach"])
app.include_router(mra_endpoints.router, prefix="/api/v1/mra", tags=["mra"])
app.include_router(auth.router)  # Auth routes already have prefix defined
app.include_router(onboarding.router)  # Onboarding routes already have prefix
app.include_router(dashboard.router)  # Dashboard routes already have prefix
app.include_router(company_brain.router, prefix="/api/v1/company-brain", tags=["company-brain"])
app.include_router(preferences.router, prefix="/api/v1/preferences", tags=["preferences"])
app.include_router(tasks_endpoints.router, prefix="/api/v1/tasks", tags=["tasks"])
app.include_router(billing.router, prefix="/api/v1/billing", tags=["billing"])
app.include_router(customer_revenue.router)

# Scan skill registry at module load
try:
    from app.intelligence.registry import skill_registry
    skill_registry.scan()
except Exception:
    pass  # Non-critical: skills scan can fail gracefully

@app.get("/")
async def root():
    return {"message": "FounderOS Neural Core Online", "status": "active"}

@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "0.1.0", "scheduler": "active"}

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
