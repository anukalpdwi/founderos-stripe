"""
LinkedIn Automation API Endpoints

Provides a unified endpoint for LinkedIn post automation:
- Understands natural language queries about posts
- Generates content using AI (IntentAnalyzer + SmartContentGenerator)
- Posts immediately or schedules for later
- Handles the full flow from query to published post

Usage:
    POST /api/v1/linkedin/create
    {
        "user_id": "user123",
        "query": "Write a post about AI trends in 2024",
        "post_now": true,
        "schedule_time": null
    }
"""


from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import uuid
import logging
import os
import httpx
import urllib.parse

from app.db.database import get_db_connection
from app.agents.marketing_agent import MarketingAgent, IntentAnalyzer, SmartContentGenerator
from app.services.content_publisher import publisher, PlatformCredentials, PostResult
from app.services.scheduler import schedule_post
from app.services.linkedin_automation import linkedin_automation

logger = logging.getLogger("linkedin_api")

router = APIRouter()

# OAuth Configuration
LINKEDIN_CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID", "")
LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "")
# This must match the redirect URL in LinkedIn Developer App
REDIRECT_URI = "http://localhost:8000/api/v1/linkedin/callback" 

# ============================================================================
# OAUTH FLOW
# ============================================================================

@router.get("/auth")
async def linkedin_auth(user_id: str = Query(...)):
    """
    Start OAuth flow: Redirect user to LinkedIn login.
    """
    if not LINKEDIN_CLIENT_ID:
        raise HTTPException(status_code=500, detail="LINKEDIN_CLIENT_ID custom environment variable not set")
    
    # State parameter to prevent CSRF and pass user_id
    state = user_id
    
    params = {
        "response_type": "code",
        "client_id": LINKEDIN_CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "scope": "openid profile w_member_social email",
    }
    
    auth_url = f"https://www.linkedin.com/oauth/v2/authorization?{urllib.parse.urlencode(params)}"
    return RedirectResponse(url=auth_url)


@router.get("/callback")
async def linkedin_callback(code: str = Query(None), state: str = Query(None), error: str = Query(None)):
    """
    Handle OAuth callback: Exchange code for access token.
    """
    if error:
        return {"success": False, "error": error, "message": "LinkedIn authorization failed"}
    
    if not code:
        raise HTTPException(status_code=400, detail="Authorization code missing")
    
    user_id = state  # We passed user_id as state
    
    try:
        # Exchange code for access token
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                "https://www.linkedin.com/oauth/v2/accessToken",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": REDIRECT_URI,
                    "client_id": LINKEDIN_CLIENT_ID,
                    "client_secret": LINKEDIN_CLIENT_SECRET,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )
            
            if token_resp.status_code != 200:
                logger.error(f"Token exchange failed: {token_resp.text}")
                raise HTTPException(status_code=400, detail=f"Failed to get token: {token_resp.text}")
            
            token_data = token_resp.json()
            access_token = token_data.get("access_token")
            expires_in = token_data.get("expires_in", 5184000) # 60 days default
            
            # Get User Profile (URN)
            profile_resp = await client.get(
                "https://api.linkedin.com/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"}
            )
            
            if profile_resp.status_code != 200:
                 logger.error(f"Profile fetch failed: {profile_resp.text}")
                 raise HTTPException(status_code=400, detail="Failed to fetch profile")
            
            profile = profile_resp.json()
            author_urn = profile.get("sub")  # format: valid user urn
            name = profile.get("name", "LinkedIn User")
            picture = profile.get("picture", "")
            
            # Save to database
            conn = get_db_connection()
            # Check if exists
            existing = conn.execute(
                "SELECT id FROM connected_accounts WHERE user_id = ? AND platform = 'linkedin'",
                (user_id,)
            ).fetchone()
            
            expires_at = datetime.now() + timedelta(seconds=expires_in)
            
            if existing:
                conn.execute("""
                    UPDATE connected_accounts 
                    SET access_token = ?, page_id = ?, account_name = ?, picture_url = ?, 
                        expires_at = ?, is_active = 1, updated_at = ?
                    WHERE user_id = ? AND platform = 'linkedin'
                """, (access_token, author_urn, name, picture, expires_at, datetime.now(), user_id))
            else:
                conn.execute("""
                    INSERT INTO connected_accounts 
                    (id, user_id, platform, account_name, access_token, page_id, picture_url, expires_at, is_active, created_at, updated_at)
                    VALUES (?, ?, 'linkedin', ?, ?, ?, ?, ?, 1, ?, ?)
                """, (str(uuid.uuid4()), user_id, name, access_token, author_urn, picture, expires_at, datetime.now(), datetime.now()))
            
            conn.commit()
            conn.close()
            
            # Redirect back to frontend
            return RedirectResponse(url="http://localhost:5173/dashboard/settings?linkedin=connected")
            
    except Exception as e:
        logger.error(f"OAuth callback error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



# ============================================================================
# REQUEST/RESPONSE MODELS
# ============================================================================

class LinkedInCreateRequest(BaseModel):
    """Request to create a LinkedIn post from a natural language query."""
    user_id: str
    query: str  # Natural language query like "Write a post about AI"
    post_now: bool = False  # If True, post immediately. If False, just generate.
    schedule_time: Optional[str] = None  # ISO datetime for scheduling


class LinkedInGenerateRequest(BaseModel):
    """Request to just generate content without posting."""
    user_id: str
    query: str
    mood: Optional[str] = None  # e.g., "professional", "casual", "inspirational"


class LinkedInPostRequest(BaseModel):
    """Request to post pre-generated content."""
    user_id: str
    content: str
    schedule_time: Optional[str] = None


class GeneratedPost(BaseModel):
    """Response model for generated content."""
    id: str
    content: str
    hashtags: List[str]
    platform: str = "linkedin"
    intent_detected: str
    authenticity_score: float
    character_count: int


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_linkedin_credentials(user_id: str) -> Optional[PlatformCredentials]:
    """Fetch LinkedIn credentials for a user from the database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT access_token, refresh_token, page_id, expires_at
        FROM connected_accounts 
        WHERE user_id = ? AND platform = 'linkedin' AND is_active = 1
    """, (user_id,))
    
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        return None
    
    return PlatformCredentials(
        platform="linkedin",
        access_token=result["access_token"],
        refresh_token=result["refresh_token"],
        author_urn=result["page_id"],  # author_urn is stored in page_id field
        expires_at=datetime.fromisoformat(result["expires_at"]) if result["expires_at"] else None
    )


def save_generated_post(user_id: str, post_id: str, content: str, hashtags: List[str], 
                        authenticity_score: float, status: str = "draft") -> None:
    """Save a generated post to the database."""
    import json
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        INSERT INTO posts (id, user_id, content, platform, hashtags, authenticity_score, 
                          created_at, status, scheduled_time)
        VALUES (?, ?, ?, 'linkedin', ?, ?, datetime('now'), ?, NULL)
    """, (post_id, user_id, content, json.dumps(hashtags), authenticity_score, status))
    
    conn.commit()
    conn.close()


# ============================================================================
# ENDPOINTS
# ============================================================================

# Initialize AI components
intent_analyzer = IntentAnalyzer()
content_generator = SmartContentGenerator()


@router.post("/generate")
async def generate_linkedin_content(request: LinkedInGenerateRequest):
    """
    Generate LinkedIn post content from a natural language query.
    
    This endpoint:
    1. Analyzes the user's query to understand intent (generate, enhance, summarize, etc.)
    2. Generates LinkedIn-optimized content using AI
    3. Returns the content for review (without posting)
    
    Example queries:
    - "Write a post about AI trends in 2024"
    - "Make this more professional: We just raised funding!"
    - "Summarize this article into a LinkedIn post: [article text]"
    """
    try:
        # Step 1: Analyze intent
        logger.info(f"Analyzing query: {request.query[:50]}...")
        intent_analysis = await intent_analyzer.analyze(request.query, platform="linkedin")
        
        logger.info(f"Detected intent: {intent_analysis.intent} (confidence: {intent_analysis.confidence})")
        
        # Step 2: Generate content
        content, hashtags, authenticity_score = await content_generator.generate(
            intent_analysis,
            platform="linkedin",
            mood=request.mood
        )
        
        # Step 3: Create response
        post_id = str(uuid.uuid4())
        
        # Save as draft
        save_generated_post(
            user_id=request.user_id,
            post_id=post_id,
            content=content,
            hashtags=hashtags,
            authenticity_score=authenticity_score,
            status="draft"
        )
        
        return {
            "success": True,
            "post": GeneratedPost(
                id=post_id,
                content=content,
                hashtags=hashtags,
                intent_detected=intent_analysis.intent,
                authenticity_score=authenticity_score,
                character_count=len(content)
            ).model_dump(),
            "message": "Content generated! Review and approve to post."
        }
        
    except Exception as e:
        logger.error(f"Content generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/create")
async def create_linkedin_post(request: LinkedInCreateRequest):
    """
    Full LinkedIn automation: query → generate → post/schedule.
    
    This is the main endpoint that handles the complete flow:
    1. Understands the user's natural language query
    2. Generates appropriate LinkedIn content
    3. Either posts immediately, schedules, or returns for review
    
    Args:
        user_id: The user's ID
        query: Natural language description of what to post
        post_now: If True, post immediately after generation
        schedule_time: ISO datetime string for scheduling (e.g., "2024-01-15T10:00:00")
    """
    try:
        # Step 1: Analyze intent and generate content
        logger.info(f"LinkedIn automation started for user {request.user_id}")
        
        intent_analysis = await intent_analyzer.analyze(request.query, platform="linkedin")
        content, hashtags, authenticity_score = await content_generator.generate(
            intent_analysis,
            platform="linkedin"
        )
        
        post_id = str(uuid.uuid4())
        
        # Step 2: Handle based on post_now and schedule_time
        if request.post_now:
            # Post immediately
            credentials = get_linkedin_credentials(request.user_id)
            
            if not credentials:
                # Save as draft and return instructions
                save_generated_post(request.user_id, post_id, content, hashtags, authenticity_score, "pending")
                return {
                    "success": False,
                    "error": "LinkedIn not connected",
                    "post": {
                        "id": post_id,
                        "content": content,
                        "hashtags": hashtags
                    },
                    "message": "LinkedIn account not connected. Please connect your account first, then try again.",
                    "action_required": "connect_linkedin"
                }
            
            # Post to LinkedIn
            result = await publisher.publish(
                platform="linkedin",
                credentials=credentials,
                content=content
            )
            
            if result.success:
                save_generated_post(request.user_id, post_id, content, hashtags, authenticity_score, "posted")
                return {
                    "success": True,
                    "post": {
                        "id": post_id,
                        "content": content,
                        "hashtags": hashtags,
                        "linkedin_post_id": result.post_id,
                        "url": result.url
                    },
                    "message": "Posted to LinkedIn successfully! 🎉"
                }
            else:
                save_generated_post(request.user_id, post_id, content, hashtags, authenticity_score, "failed")
                return {
                    "success": False,
                    "error": result.error,
                    "post": {
                        "id": post_id,
                        "content": content,
                        "hashtags": hashtags
                    },
                    "message": f"Failed to post: {result.error}"
                }
        
        elif request.schedule_time:
            # Schedule for later
            try:
                scheduled_dt = datetime.fromisoformat(request.schedule_time.replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid schedule_time format. Use ISO format.")
            
            # Verify LinkedIn is connected
            credentials = get_linkedin_credentials(request.user_id)
            if not credentials:
                return {
                    "success": False,
                    "error": "LinkedIn not connected",
                    "post": {
                        "id": post_id,
                        "content": content,
                        "hashtags": hashtags
                    },
                    "message": "LinkedIn account not connected. Please connect your account first.",
                    "action_required": "connect_linkedin"
                }
            
            # Schedule the post
            scheduled_post_id = schedule_post(
                user_id=request.user_id,
                content=content,
                platforms=["linkedin"],
                scheduled_time=scheduled_dt
            )
            
            return {
                "success": True,
                "post": {
                    "id": scheduled_post_id,
                    "content": content,
                    "hashtags": hashtags,
                    "scheduled_time": scheduled_dt.isoformat()
                },
                "message": f"Post scheduled for {scheduled_dt.strftime('%B %d, %Y at %I:%M %p')}"
            }
        
        else:
            # Just generate and save as draft
            save_generated_post(request.user_id, post_id, content, hashtags, authenticity_score, "draft")
            return {
                "success": True,
                "post": {
                    "id": post_id,
                    "content": content,
                    "hashtags": hashtags,
                    "intent_detected": intent_analysis.intent,
                    "authenticity_score": authenticity_score
                },
                "message": "Content generated! Review and use /post to publish."
            }
            
    except Exception as e:
        logger.error(f"LinkedIn automation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/post")
async def post_to_linkedin(request: LinkedInPostRequest):
    """
    Post pre-written content to LinkedIn.
    
    Use this endpoint when you already have the content and just want to post it.
    """
    try:
        credentials = get_linkedin_credentials(request.user_id)
        
        if not credentials:
            raise HTTPException(
                status_code=400, 
                detail="LinkedIn not connected. Please connect your account first."
            )
        
        if request.schedule_time:
            # Schedule for later
            try:
                scheduled_dt = datetime.fromisoformat(request.schedule_time.replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid schedule_time format")
            
            post_id = schedule_post(
                user_id=request.user_id,
                content=request.content,
                platforms=["linkedin"],
                scheduled_time=scheduled_dt
            )
            
            return {
                "success": True,
                "post_id": post_id,
                "scheduled_time": scheduled_dt.isoformat(),
                "message": f"Scheduled for {scheduled_dt.strftime('%B %d, %Y at %I:%M %p')}"
            }
        else:
            # Post immediately
            result = await publisher.publish(
                platform="linkedin",
                credentials=credentials,
                content=request.content
            )
            
            if result.success:
                return {
                    "success": True,
                    "post_id": result.post_id,
                    "url": result.url,
                    "message": "Posted to LinkedIn successfully! 🎉"
                }
            else:
                raise HTTPException(status_code=500, detail=result.error)
                
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"LinkedIn post failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/status")
async def get_linkedin_status(user_id: str = Query(...)):
    """
    Check if LinkedIn is connected and get account info.
    """
    credentials = get_linkedin_credentials(user_id)
    
    if not credentials:
        return {
            "connected": False,
            "message": "LinkedIn not connected",
            "action": "connect"
        }
    
    # Check if token is expired
    if credentials.expires_at and credentials.expires_at < datetime.now():
        return {
            "connected": True,
            "expired": True,
            "message": "LinkedIn token expired. Please reconnect.",
            "action": "reconnect"
        }
    
    return {
        "connected": True,
        "expired": False,
        "author_urn": credentials.author_urn,
        "message": "LinkedIn connected and ready"
    }


@router.get("/drafts")
async def get_draft_posts(user_id: str = Query(...)):
    """
    Get all draft LinkedIn posts for a user.
    """
    import json
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT id, content, hashtags, authenticity_score, created_at
        FROM posts 
        WHERE user_id = ? AND platform = 'linkedin' AND status = 'draft'
        ORDER BY created_at DESC
        LIMIT 20
    """, (user_id,))
    
    drafts = cursor.fetchall()
    conn.close()
    
    return {
        "drafts": [
            {
                "id": d["id"],
                "content": d["content"],
                "hashtags": json.loads(d["hashtags"]) if d["hashtags"] else [],
                "authenticity_score": d["authenticity_score"],
                "created_at": d["created_at"]
            }
            for d in drafts
        ],
        "count": len(drafts)
    }


# ============================================================================
# BROWSER AUTOMATION ENDPOINTS (No API required)
# ============================================================================

class BrowserPostRequest(BaseModel):
    """Request to post via browser automation."""
    content: str
    headless: bool = False  # Set to False to see the browser


@router.post("/browser/login")
async def browser_login():
    """
    Open a browser window for manual LinkedIn login.
    
    This saves the session so future posts don't require login.
    Run this once to authenticate, then use /browser/post for posting.
    
    The browser will open - login manually - session will be saved automatically.
    """
    try:
        success, message = await linkedin_automation.manual_login()
        
        return {
            "success": success,
            "message": message
        }
    except Exception as e:
        logger.error(f"Browser login failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/check-cookies")
async def check_cookies():
    """
    Check if LinkedIn session cookies in .env are valid.
    Returns connection status and user name.
    """
    try:
        from app.services.linkedin_http import check_connection
        connected, message = await check_connection()
        return {
            "connected": connected,
            "name": message if connected else "",
            "message": message
        }
    except Exception as e:
        logger.error(f"Cookie check failed: {e}")
        return {
            "connected": False,
            "name": "",
            "message": f"Error: {str(e)[:100]}"
        }


class SaveCookiesRequest(BaseModel):
    li_at: str
    jsessionid: str


@router.post("/save-cookies")
async def save_cookies(request: SaveCookiesRequest):
    """
    Save LinkedIn session cookies to .env and validate them.
    """
    li_at = request.li_at.strip()
    jsessionid = request.jsessionid.strip().strip('"')
    
    if not li_at or not jsessionid:
        return {"success": False, "message": "Both li_at and JSESSIONID are required"}
    
    # Validate cookies by calling LinkedIn API
    import httpx
    cookie_str = f'li_at={li_at}; JSESSIONID="{jsessionid}"'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Cookie': cookie_str,
        'Csrf-Token': jsessionid,
    }
    
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get("https://www.linkedin.com/voyager/api/me", headers=headers)
            
            if resp.status_code != 200:
                return {"success": False, "message": f"Cookies are invalid (HTTP {resp.status_code}). Double-check the values."}
            
            data = resp.json()
            name = data.get("miniProfile", {}).get("firstName", "User")
            full_name = f"{name} {data.get('miniProfile', {}).get('lastName', '')}"
    except Exception as e:
        return {"success": False, "message": f"Could not validate cookies: {str(e)[:100]}"}
    
    # Save to .env file
    import re
    from pathlib import Path
    env_path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
    
    try:
        if env_path.exists():
            content = env_path.read_text(encoding='utf-8')
            content = re.sub(r'LINKEDIN_LI_AT=.*', f'LINKEDIN_LI_AT={li_at}', content)
            content = re.sub(r'LINKEDIN_JSESSIONID=.*', f'LINKEDIN_JSESSIONID={jsessionid}', content)
            env_path.write_text(content, encoding='utf-8')
        else:
            with open(env_path, 'a', encoding='utf-8') as f:
                f.write(f"\nLINKEDIN_LI_AT={li_at}\n")
                f.write(f"LINKEDIN_JSESSIONID={jsessionid}\n")
        
        # Reload env vars in current process so they take effect immediately
        os.environ['LINKEDIN_LI_AT'] = li_at
        os.environ['LINKEDIN_JSESSIONID'] = jsessionid
        
        logger.info(f"LinkedIn cookies saved for {full_name}")
        return {"success": True, "message": f"Connected as {full_name}!", "name": full_name}
    except Exception as e:
        # Even if file write fails, set env vars for current session
        os.environ['LINKEDIN_LI_AT'] = li_at
        os.environ['LINKEDIN_JSESSIONID'] = jsessionid
        return {"success": True, "message": f"Connected as {full_name} (env vars set for this session)"}


@router.post("/browser/post")
async def browser_post(request: BrowserPostRequest):
    """
    Post to LinkedIn using browser automation.
    
    NO API CREDENTIALS REQUIRED - this automates a real browser.
    
    First run /browser/login to save your session, then use this to post.
    
    Args:
        content: The text to post
        headless: If True, browser runs in background. If False, you can see it.
    """
    try:
        if not request.content.strip():
            raise HTTPException(status_code=400, detail="Content cannot be empty")
        
        logger.info(f"📤 Starting browser post (headless={request.headless})")
        
        success, message = await linkedin_automation.post(
            content=request.content,
            headless=request.headless
        )
        
        if success:
            return {
                "success": True,
                "message": message,
                "content_posted": request.content[:100] + "..." if len(request.content) > 100 else request.content
            }
        else:
            return {
                "success": False,
                "error": message
            }
            
    except Exception as e:
        logger.error(f"Browser post failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/browser/create")
async def browser_create_and_post(request: LinkedInCreateRequest):
    """
    Full automation: Generate content with AI and post via browser.
    
    Combines AI content generation with browser automation posting.
    NO API CREDENTIALS REQUIRED.
    
    Before using: Run /browser/login once to save your session.
    """
    try:
        # Step 1: Generate content
        logger.info(f"Generating content for: {request.query[:50]}...")
        
        intent_analysis = await intent_analyzer.analyze(request.query, platform="linkedin")
        content, hashtags, authenticity_score = await content_generator.generate(
            intent_analysis,
            platform="linkedin"
        )
        
        full_content = content + "\n\n" + " ".join(hashtags) if hashtags else content
        
        if not request.post_now:
            # Just return generated content
            return {
                "success": True,
                "action": "generated",
                "post": {
                    "content": full_content,
                    "hashtags": hashtags,
                    "authenticity_score": authenticity_score
                },
                "message": "Content generated! Set post_now=true to post it."
            }
        
        # Step 2: Post via browser
        logger.info("📤 Posting via browser automation...")
        
        success, message = await linkedin_automation.post(
            content=full_content,
            headless=True  # Run in background
        )
        
        return {
            "success": success,
            "action": "posted" if success else "failed",
            "post": {
                "content": full_content,
                "hashtags": hashtags,
                "authenticity_score": authenticity_score
            },
            "message": message
        }
        
    except Exception as e:
        logger.error(f"Browser create failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
