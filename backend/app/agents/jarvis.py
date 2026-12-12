# -*- coding: utf-8 -*-
"""
 JARVIS  The FounderOS Orchestrator Agent

The central AI brain that understands user queries, delegates to specialist agents,
answers business questions directly, and remembers everything.

Like Iron Man's Jarvis  one AI that controls the whole system.
"""

import os
import json
import uuid
import logging
import re
import yaml
from datetime import datetime
from typing import Optional, Dict, Any, List, Literal
from enum import Enum
from dotenv import load_dotenv

from app.services.ucp_service import UCPService
from app.services.memory_service import get_high_confidence_memories, MemoryType
from app.agents.protocols import (
    ACPRouter, ACPMessage, AgentRole, MessageType,
    ATXPLedger, ATXPTransaction, TransactionStatus,
    create_email_transaction, create_linkedin_transaction, create_save_prospect_transaction
)
from app.services.toon_util import to_toon

load_dotenv()

logger = logging.getLogger(__name__)


# =============================================================================
# IRONMAN JARVIS PROMPT LOADER
# =============================================================================

def _load_jarvis_prompt() -> dict:
    """Load the specialized Ironman Jarvis prompt."""
    prompt_path = os.path.join(
        os.path.dirname(__file__), "prompts", "jarvis_system.yaml"
    )
    try:
        import yaml
        with open(prompt_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load jarvis_system.yaml: {e}")
        return {
            "system_prompt": "You are Jarvis, the AI Chief of Staff. Be sophisticated, loyal, and proactive.",
            "user_template": "{ucp_context}\n\nUSER MESSAGE: {user_message}"
        }


# =============================================================================
# INTENT CLASSIFICATION
# =============================================================================

class JarvisIntent(str, Enum):
    """What Jarvis understands the user wants."""
    DIRECT_ANSWER = "direct_answer"          # General question  answer directly
    GENERATE_CONTENT = "generate_content"    # Marketing content  delegate to CMO
    EXECUTE_ACTION = "execute_action"        # Actually DO something (post, publish, schedule)
    ANALYZE_MARKET = "analyze_market"        # Research request  future Market Researcher
    SALES_TASK = "sales_task"                # Sales/outreach  Email Outreach Agent
    OUTREACH_EMAIL = "outreach_email"        # Email outreach  Email Outreach Agent pipeline
    FINANCIAL_QUERY = "financial_query"      # Money/runway  future CFO Agent
    SYSTEM_COMMAND = "system_command"        # App-level command (show posts, etc.)
    CASUAL_CHAT = "casual_chat"              # Greeting or small talk
    APPROVAL_ACTION = "approval_action"      # Approve/reject a pending task
    CREATE_SKILL = "create_skill"            # Teach Jarvis a new procedural memory skill
    PROACTIVE_BRIEF = "proactive_brief"      # "Brief me" / "What's new?" / Daily Brief
    USAGE_STATS = "usage_stats"              # "Show me costs" / "Token usage"

# Content generation patterns
CONTENT_PATTERNS = [
    r"(write|create|generate|draft|make|compose)\s.*(post|content|tweet|thread|article|caption|copy)",
    r"(post|tweet|thread|caption)\s.*(about|on|for|regarding)",
    r"(linkedin|twitter|instagram|facebook|youtube|discord)\s.*(post|content)",
    r"(content|post)\s.*(for|on)\s.*(linkedin|twitter|instagram|facebook)",
]

RESEARCH_PATTERNS = [
    # Explicit research / analysis verbs
    r"(research|analyze|study|investigate|explore|compare)\s.*(market|competitor|industry|trend|company|companies|startup|startups|funding|landscape)",
    # Questions about competitors / landscape / startups / ecosystems
    r"(what|how|who|which)\s.*(competitor|competitors|market\s*share|industry|trend|startups?|companies)\b",
    # Queries asking for top / funded / recent / best companies or startups
    r"(find|look\s*up|search|list|identify|show|give\s*me|tell\s*me\s*about)\s.*(top\s*\d+|recent|funded|latest|best|fastest\s*growing|emerging)?\s.*(companies|startups|funding|investors|competitors|landscape|unicorns|ecosystem)\b",
    # Direct venture, funding, and round queries
    r".*\b(raised|raising|funding|funded|valuation|seed\s*round|series\s*[a-d])\b.*",
]

SALES_PATTERNS = [
    # Explicit lead gen / prospect discovery / emails for outreach
    r"(find|generate|get|discover|search|look\s*for|target)\s.*(leads|prospects|customers|contacts|emails|decision\s*makers)",
    r"(lead\s*gen|lead\s*generation|prospect\s*discovery|email\s*discovery)",
    r"(sales\s*pipeline|deals\s*pipeline|crm\s*leads)",
    r"(find_founders|find\s*founders\s*(for\s*outreach|to\s*email|to\s*pitch|leads))",
    r"(find\s*me|get\s*me|search\s*for)\s.*\d+.*\b(leads|prospects|emails|contacts|founder\s*leads)\b",
]

OUTREACH_PATTERNS = [
    r"(write|draft|compose|create|generate)\s.*(cold\s*email|outreach\s*email|email\s*to|sales\s*email|campaign|outreach|sequence)",
    r"(reach\s*out\s*to|email|target)\s.*(about|regarding|and\s+draft|and\s+create)",
    r"(cold\s*email|outreach|email|campaign)\s.*(to|for|about)\s",
    r"(outbound|outreach|cold\s*email|pitch\s*email|sdr\s*task)",
    r"(email|reach\s*out\s*to|target)\s.*(prospect|lead|ceo|cto|vp|director|founder|manager|investor|vc)",
    r"(prospect|lead|target)\s.*(email|outreach|reach\s*out|campaign)",
    r"(outreach|reach\s*out|convince)\s.*(them|prospects|leads|founders|all)",
    r"^(draft|write|send|generate)\s*(cold\s*)?(email|emails|outreach|campaign|pitch)s?$",
    # Direct email commands: "Email john@gmail.com with Hi!" or "Send email to john@gmail.com"
    r"^(email|send\s*(an?\s*)?email(\s+to)?)\s+[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
    # Matches "Email John saying/with Hi"
    r"^(email|send\s*(an?\s*)?email\s+to)\s+.{2,}\s+(with|saying|message|that|and\s*say)",
    # Bare email address anywhere in a short message
    r"email\s+[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
    # Catch-all for "Email <Name>" or "Outreach to <Name>" or "Target <Name>"
    r"^(email|send\s*(an?\s*)?email(\s+to)?|outreach\s+to|target)\s+[a-zA-Z0-9\s]+",
]

FINANCIAL_PATTERNS = [
    r"(runway|burn\s*rate|revenue|expenses|financials|mrr|arr)",
    r"(how\s*much\s*money|cash\s*in\s*bank)",
    r"(burn\s*rate|runway|revenue|profit|loss|budget|cash\s*flow)",
    r"(how\s*much|forecast|projection|financial)",
    r"(cost|expense|pricing|valuation)",
]

SKILL_PATTERNS = [
    r"(learn|create|build|save)\s.*(skill|routine|sop|procedure)",
    r"(teach\s*you|remember\s*how\s*to)",
]

SYSTEM_PATTERNS = [
    r"(show|list|get|display)\s.*(posts|content|history|analytics|stats)",
    r"(check|status|what|progress)\s.*(agent|task|pending|approval)",
]

BRIEF_PATTERNS = [
    r"(brief\s*me|daily\s*brief|morning\s*report|morning\s*brief)",
    r"(what'?s?\s*new|what\s*happened|any\s*updates|give\s*me\s*updates)",
    r"(status\s*report|intelligence\s*brief|catch\s*me\s*up)",
    r"(what\s*should\s*i\s*(do|focus|work\s*on)\s*(today|now|next))",
    r"(pending\s*items|action\s*items|what'?s?\s*urgent)",
]

USAGE_PATTERNS = [
    r"(token|api)\s*(usage|cost|spend|bill|consumption)",
    r"(how\s*much|show\s*me)\s*(am\s*i\s*)?(spend|cost|using)",
    r"(cost|usage)\s*(dashboard|report|summary|breakdown)",
    r"(cache\s*(stats|savings|hits))",
]


CASUAL_PATTERNS = [
    r"^(hi|hello|hey|sup|yo|good\s*(morning|evening|afternoon|night))",
    r"^(thanks|thank\s*you|thx|cheers)",
    r"^(how\s*are\s*you|what'?s?\s*up|how'?s?\s*it\s*going)",
]

# ACTION EXECUTION patterns  user wants Jarvis to DO something
EXECUTE_PATTERNS = [
    r"\b(post|publish|send|push|share)\s+(it|this|that|them|now|immediately|all)\b",
    r"\b(send)\s+(the\s+)?(email|emails|draft|drafts|message|messages)\b",
    r"\b(post|publish|send|push|share)\s+(it|this|that|them)?\s*(to|on)\s+(linkedin|twitter|x|instagram|facebook|discord)\b",
    r"\b(go ahead|do it|ship it|let'?s go)\b",
    r"^(yes|yep|yeah|yup|sure|ok|okay|absolutely|definitely)$",
]

APPROVAL_PATTERNS = [
    r"(reject|deny|cancel|don'?t|discard|no\s*thanks|nah|nope)",
]


class IntentClassifier:
    """Classifies user messages into intents."""
    
    def __init__(self):
        self.model = None
        self._configure_ai()
    
    def _configure_ai(self):
        """Configure Gemini for smart intent classification."""
        try:
            import google.generativeai as genai
            api_key = os.getenv("GOOGLE_API_KEY", "")
            if api_key:
                genai.configure(api_key=api_key)
                self.model = genai.GenerativeModel("models/gemini-2.0-flash")
                logger.info(" Jarvis IntentClassifier: Gemini configured")
        except Exception as e:
            logger.warning(f" Jarvis IntentClassifier: Gemini unavailable: {e}")
    
    def classify(self, message: str) -> Dict[str, Any]:
        """Classify intent using patterns (fast, no API call needed)."""
        msg_lower = message.lower().strip()
        
        # Check patterns in priority order
        for pattern in CASUAL_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.CASUAL_CHAT, "confidence": 0.95, "details": {}}
        
        # EXECUTE  check FIRST (stricter patterns now)
        for pattern in EXECUTE_PATTERNS:
            if re.search(pattern, msg_lower):
                target_platform = None
                for p in ["linkedin", "twitter", "x", "instagram", "facebook", "discord"]:
                    if p in msg_lower:
                        target_platform = "x" if p == "twitter" else p
                        break
                return {
                    "intent": JarvisIntent.EXECUTE_ACTION,
                    "confidence": 0.95,
                    "details": {"target_platform": target_platform}
                }
        
        for pattern in CONTENT_PATTERNS:
            if re.search(pattern, msg_lower):
                platform = "linkedin"  # default
                for p in ["linkedin", "twitter", "x", "instagram", "facebook", "youtube", "discord"]:
                    if p in msg_lower:
                        platform = "x" if p == "twitter" else p
                        break
                return {
                    "intent": JarvisIntent.GENERATE_CONTENT,
                    "confidence": 0.9,
                    "details": {"platform": platform, "topic": message}
                }
        
        for pattern in APPROVAL_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.APPROVAL_ACTION, "confidence": 0.8, "details": {}}
        
        for pattern in SYSTEM_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.SYSTEM_COMMAND, "confidence": 0.85, "details": {}}

        for pattern in SKILL_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.CREATE_SKILL, "confidence": 0.9, "details": {"query": message}}
        
        for pattern in BRIEF_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.PROACTIVE_BRIEF, "confidence": 0.95, "details": {}}
        
        for pattern in USAGE_PATTERNS:
            if re.search(pattern, msg_lower):
                return {"intent": JarvisIntent.USAGE_STATS, "confidence": 0.9, "details": {}}

        # Semantic Intent & Execution Planner (replaces brittle keyword ordering)
        from app.core.intent_planner import IntentPlanner
        from app.core.task_context import Capability

        plan = IntentPlanner.plan_deterministic(message)
        cap_to_intent = {
            Capability.LEAD_DISCOVERY: JarvisIntent.SALES_TASK,
            Capability.OUTREACH: JarvisIntent.OUTREACH_EMAIL,
            Capability.RESEARCH: JarvisIntent.ANALYZE_MARKET,
            Capability.FUNDRAISING: JarvisIntent.ANALYZE_MARKET,
            Capability.MARKETING: JarvisIntent.GENERATE_CONTENT,
            Capability.SALES: JarvisIntent.SALES_TASK,
            Capability.GENERAL: JarvisIntent.DIRECT_ANSWER,
        }
        mapped_intent = cap_to_intent.get(plan.capability, JarvisIntent.DIRECT_ANSWER)
        return {
            "intent": mapped_intent,
            "confidence": plan.confidence,
            "details": {
                "query": message,
                "plan": plan.model_dump(),
            },
        }


# =============================================================================
# CONVERSATION MEMORY
# =============================================================================

class ConversationMemory:
    """Manages Jarvis conversation persistence."""
    
    @staticmethod
    def create_conversation(user_id: str, title: str = "New Conversation") -> str:
        """Create a new conversation thread."""
        from app.db.database import get_db_connection
        conv_id = str(uuid.uuid4())
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO jarvis_conversations (id, user_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (conv_id, user_id, title, datetime.now(), datetime.now()))
        conn.commit()
        conn.close()
        return conv_id
    
    @staticmethod
    def save_message(conversation_id: str, user_id: str, role: str, content: str,
                     agent_used: str = None, intent: str = None, metadata: dict = None):
        """Save a message to the conversation."""
        from app.db.database import get_db_connection
        msg_id = str(uuid.uuid4())
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO jarvis_messages (id, conversation_id, user_id, role, content, agent_used, intent, metadata, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (msg_id, conversation_id, user_id, role, content, agent_used, intent,
              json.dumps(metadata or {}), datetime.now()))
        # Update conversation timestamp
        conn.execute("""
            UPDATE jarvis_conversations SET updated_at = ? WHERE id = ?
        """, (datetime.now(), conversation_id))
        conn.commit()
        conn.close()
        return msg_id
    
    @staticmethod
    def get_conversation_history(conversation_id: str, limit: int = 50) -> List[Dict]:
        """Get messages from a conversation."""
        from app.db.database import get_db_connection
        conn = get_db_connection()
        rows = conn.execute("""
            SELECT id, role, content, agent_used, intent, metadata, created_at
            FROM jarvis_messages 
            WHERE conversation_id = ?
            ORDER BY created_at ASC
            LIMIT ?
        """, (conversation_id, limit)).fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    @staticmethod
    def get_user_conversations(user_id: str, limit: int = 20) -> List[Dict]:
        """Get all conversations for a user."""
        from app.db.database import get_db_connection
        conn = get_db_connection()
        rows = conn.execute("""
            SELECT c.id, c.title, c.summary, c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM jarvis_messages WHERE conversation_id = c.id) as message_count
            FROM jarvis_conversations c
            WHERE c.user_id = ? AND c.is_active = 1
            ORDER BY c.updated_at DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    @staticmethod
    def update_conversation_title(conversation_id: str, title: str):
        """Update conversation title (auto-generated from first message)."""
        from app.db.database import get_db_connection
        conn = get_db_connection()
        conn.execute("""
            UPDATE jarvis_conversations SET title = ?, updated_at = ? WHERE id = ?
        """, (title, datetime.now(), conversation_id))
        conn.commit()
        conn.close()


# =============================================================================
# CONTEXT ASSEMBLY  THE "LONGEST MEMORY"
# =============================================================================

class ContextAssembler:
    """
    Builds the mega-context that makes Jarvis remember everything.
    Uses the User Context Protocol (UCP) as the primary personalization engine.
    """
    
    @staticmethod
    def build_structured_context(user_id: str, conversation_id: Optional[str] = None) -> Dict[str, str]:
        """Assemble structured context for the new Jarvis Master Prompt."""
        context_dict = {
            "founder_name": "sir/ma'am",
            "ucp_prefix": "",
            "skill_headers": "",
            "conversation_toon": "",
            "episodic_memories": ""
        }
        
        # 1. Internal helper for founder name
        try:
            memories = get_high_confidence_memories(user_id, min_confidence=0.7)
            if MemoryType.CONTEXT in memories and "name" in memories[MemoryType.CONTEXT]:
                context_dict["founder_name"] = memories[MemoryType.CONTEXT]["name"]["value"]
        except Exception as e:
            logger.warning(f"Could not get founder name: {e}")

        # 2. UCP PREFIX (Static + Company DNA + Dynamic + Proactive)
        try:
            static = UCPService._get_static_context(user_id)
            dna = UCPService._get_company_dna(user_id)
            dynamic = UCPService._get_dynamic_context(user_id, conversation_id)
            proactive = UCPService._get_proactive_context(user_id)
            
            ucp_parts = []
            if static: ucp_parts.append(f"Static Context:\n{static}")
            if dna: ucp_parts.append(f"Company DNA:\n{dna}")
            if dynamic: ucp_parts.append(f"Current Status:\n{dynamic}")
            if proactive: ucp_parts.append(f"Live Signals:\n{proactive}")
            
            context_dict["ucp_prefix"] = "\n\n".join(ucp_parts)
        except Exception as e:
            logger.warning(f"Could not build ucp_prefix: {e}")

        # 3. EPISODIC MEMORIES (Memory Bridge)
        try:
            context_dict["episodic_memories"] = UCPService._get_memory_bridge(user_id)
        except Exception as e:
            logger.warning(f"Could not load episodic memories: {e}")

        # 4. SKILL HEADERS
        try:
            from app.agents.skill_library import scan_skills_directory
            context_dict["skill_headers"] = scan_skills_directory()
        except Exception as e:
            logger.warning(f"Could not load skill headers: {e}")

        # 5. CONVERSATION TOON (History)
        if conversation_id:
            try:
                history = ConversationMemory.get_conversation_history(conversation_id, limit=30)
                if history:
                    # Previous messages as TOON
                    older_ones = history[:-3][-20:] # Last 20 before the final 3
                    recent_3 = history[-3:]
                    
                    toon_history = []
                    if older_ones:
                        toon_history.append("HISTORICAL CONTEXT (TOON):")
                        toon_history.append(to_toon(older_ones, "conversation_history"))
                        toon_history.append("")
                    
                    toon_history.append("RECENT INTERACTION:")
                    for msg in recent_3:
                        role = "User" if msg["role"] == "user" else "Jarvis"
                        toon_history.append(f"{role}: {msg['content']}")
                    
                    context_dict["conversation_toon"] = "\n".join(toon_history)
            except Exception as e:
                logger.warning(f"Could not load conversation history: {e}")
        
        return context_dict

    @staticmethod
    def build_full_context(user_id: str, conversation_id: str = None) -> str:
        """Assemble the complete context for Jarvis using UCP."""
        sections = []
        
        # 1. CORE UCP CONTEXT (Static + Dynamic + Memory)
        try:
            ucp_context = UCPService.get_user_context(user_id, conversation_id)
            if ucp_context:
                sections.append(ucp_context)
        except Exception as e:
            logger.warning(f"Could not load UCP context: {e}")
        
        # 2. Recent conversation history (Session specific)
        if conversation_id:
            try:
                history = ConversationMemory.get_conversation_history(conversation_id, limit=30)
                if history:
                    # Keep most recent 5 as plain text, TOON-ify the rest
                    recent_5 = history[-5:]
                    older_ones = history[:-5][-15:] # Take 15 before that
                    
                    sections.append("")
                    sections.append("=" * 60)
                    sections.append(" CONVERSATION SO FAR")
                    sections.append("=" * 60)
                    
                    if older_ones:
                        sections.append("DEEP HISTORY (Condensed):")
                        sections.append(to_toon(older_ones, "older_messages"))
                        sections.append("")
                    
                    sections.append("RECENT MESSAGES:")
                    for msg in recent_5:
                        role_label = "User" if msg["role"] == "user" else "Jarvis"
                        sections.append(f"{role_label}: {msg['content'][:2000]}")
            except Exception as e:
                logger.warning(f"Could not load conversation history: {e}")
        
        # 3. Recent posts/content
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            recent_posts = conn.execute("""
                SELECT content, platform, status, created_at
                FROM posts WHERE user_id = ? 
                ORDER BY created_at DESC LIMIT 5
            """, (user_id,)).fetchall()
            conn.close()
            
            if recent_posts:
                sections.append("")
                sections.append("=" * 60)
                sections.append(" RECENT POSTS (for context)")
                sections.append("=" * 60)
                posts_data = [dict(p) for p in recent_posts]
                sections.append(to_toon(posts_data, "recent_posts"))
        except Exception as e:
            logger.warning(f"Could not load recent posts: {e}")
            
        # 4. AVAILABLE SKILLS
        try:
            from app.agents.skill_library import scan_skills_directory
            skills_summary = scan_skills_directory()
            sections.append("")
            sections.append("=" * 60)
            sections.append(" AVAILABLE SKILLS (Procedural Memory)")
            sections.append("=" * 60)
            sections.append("You have access to the following dynamic skills. If the user asks for something covered by these, use them:")
            sections.append(skills_summary)
        except Exception as e:
            logger.warning(f"Could not load skill library: {e}")
        
        return "\n".join(sections) if sections else ""


# =============================================================================
# JARVIS ORCHESTRATOR  THE BRAIN
# =============================================================================

class JarvisOrchestrator:
    """
    The central AI brain of FounderOS.
    
    Understands queries, delegates to specialist agents,
    answers questions, and remembers everything.
    """
    
    def __init__(self):
        self.intent_classifier = IntentClassifier()
        self.context_assembler = ContextAssembler()
        self.conversation_memory = ConversationMemory()
        self.gemini_model = None
        self.groq_client = None
        self.anthropic_client = None
        # Pending actions per conversation  content waiting to be posted
        self._pending_actions: Dict[str, Dict[str, Any]] = {}
        self._outreach_contexts: Dict[str, Dict[str, Any]] = {}
        self._configure_ai()
        logger.info(" Jarvis Orchestrator initialized")
    
    def _configure_ai(self):
        """Configure AI providers  Anthropic primary, Gemini/Groq fallback."""
        # Primary: Anthropic
        try:
            from anthropic import AsyncAnthropic
            anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
            if anthropic_key and anthropic_key != "your_anthropic_api_key_here":
                self.anthropic_client = AsyncAnthropic(api_key=anthropic_key)
                logger.info("✅ Jarvis: Anthropic configured (primary)")
            else:
                logger.warning("⚠️ Jarvis: Anthropic API key missing or default")
        except Exception as e:
            logger.warning(f"❌ Jarvis: Anthropic setup failed: {e}")

        # Secondary: Gemini
        try:
            import google.generativeai as genai
            api_key = os.getenv("GOOGLE_API_KEY", "")
            if api_key:
                genai.configure(api_key=api_key)
                # Try 2.0-flash, but have a reference for potential fallbacks
                self.gemini_model = genai.GenerativeModel("gemini-3.6-flash")
                logger.info("✅ Jarvis: Gemini configured (secondary)")
            else:
                logger.warning("⚠️ Jarvis: Google API key missing")
        except Exception as e:
            logger.warning(f"❌ Jarvis: Gemini setup failed: {e}")
        
        # Fallback: Groq
        try:
            from groq import AsyncGroq
            groq_key = os.getenv("GROQ_API_KEY", "")
            if groq_key:
                self.groq_client = AsyncGroq(api_key=groq_key)
                logger.info("✅ Jarvis: Groq configured (fallback)")
            else:
                logger.warning("⚠️ Jarvis: Groq API key missing")
        except Exception as e:
            logger.warning(f"❌ Jarvis: Groq setup failed: {e}")

        # Final Fallback: Simulation Mode (Mock AI) — disabled by default for production quality
        self.simulation_mode = os.getenv("ALLOW_AI_MOCK_FALLBACK", "false").lower() == "true"
        if self.simulation_mode:
            logger.info("🛠️ Jarvis Simulation Mode enabled (Fallback for missing/invalid keys)")
    
    async def process_message(
        self,
        user_id: str,
        message: str,
        conversation_id: Optional[str] = None,
        status_callback=None
    ) -> Dict[str, Any]:
        """
        Process a user message  the main entry point.
        
        Returns:
            {
                "response": str,           # Jarvis's reply
                "intent": str,             # What Jarvis understood
                "agent_used": str,         # Which agent handled it
                "conversation_id": str,    # For persistence
                "metadata": dict           # Extra data (generated post, etc.)
            }
        """
        logger.info(f" Jarvis processing: {message[:80]}...")
        
        # Step 1: Get or create conversation
        if not conversation_id:
            conversation_id = self.conversation_memory.create_conversation(
                user_id, 
                title=message[:50] + ("..." if len(message) > 50 else "")
            )
            logger.info(f" New conversation created: {conversation_id[:8]}...")
        
        # Step 2: Save user message
        self.conversation_memory.save_message(
            conversation_id, user_id, "user", message
        )
        
        if status_callback: await status_callback("Analyzing Intent...")

        # Step 3: Classify intent with conversation history context
        history = self.conversation_memory.get_conversation_history(conversation_id, limit=10)
        outreach_ctx = self._outreach_contexts.get(conversation_id) if conversation_id else None
        intent_result = self.intent_classifier.classify(message)
        intent = intent_result["intent"]

        # Context continuity: keep active outreach threads inside OUTREACH_EMAIL
        # when user answers questions, pivots ("ok leave it, just send..."), or picks a route ("mail him", "use X")
        msg_low = message.lower().strip()
        is_explicit_other_task = bool(re.search(
            r"\b(find|list|discover)\b.{0,30}\b(leads?|prospects?|founders?|startups?)\b|\b(linkedin|twitter|instagram)\s+post\b|\bpost\s+on\s+linkedin\b",
            msg_low,
        ))
        is_send_approval_only = bool(re.match(
            r"^(?:yes|yep|yeah|sure|ok|okay)?\s*(?:send\s+(?:it|this|that|the\s+email)?(?:\s+(?:on|via|by)\s+(?:e?mail|gmail))?|post\s+it|mail\s+it|go\s+ahead|do\s+it|ship\s+it|approve)[.!]?$",
            msg_low,
        ))
        has_pending_ready_action = any(
            (k == conversation_id or str(k).startswith(f"{conversation_id}_"))
            and self._pending_actions.get(k, {}).get("action") in {"send_email", "publish", "trigger_lead_handoff"}
            for k in self._pending_actions.keys()
        )
        if has_pending_ready_action and is_send_approval_only:
            intent = JarvisIntent.EXECUTE_ACTION
            intent_result["confidence"] = 0.98
        elif outreach_ctx and not is_explicit_other_task:
            intent = JarvisIntent.OUTREACH_EMAIL
            intent_result["confidence"] = 0.96
        else:
            # Refine ambiguous/contextual intents via IntentPlanner with conversation history
            from app.core.intent_planner import IntentPlanner
            from app.core.task_context import Capability

            if intent not in {
                JarvisIntent.CASUAL_CHAT, JarvisIntent.EXECUTE_ACTION, JarvisIntent.APPROVAL_ACTION,
                JarvisIntent.SYSTEM_COMMAND, JarvisIntent.CREATE_SKILL, JarvisIntent.PROACTIVE_BRIEF,
                JarvisIntent.USAGE_STATS,
            }:
                plan = await IntentPlanner.plan_with_llm(
                    goal=message,
                    conversation_history=history,
                    llm_callable=self._call_ai if (self.gemini_model or self.groq_client or self.anthropic_client) else None,
                )
                cap_to_intent = {
                    Capability.LEAD_DISCOVERY: JarvisIntent.SALES_TASK,
                    Capability.OUTREACH: JarvisIntent.OUTREACH_EMAIL,
                    Capability.RESEARCH: JarvisIntent.ANALYZE_MARKET,
                    Capability.FUNDRAISING: JarvisIntent.ANALYZE_MARKET,
                    Capability.MARKETING: JarvisIntent.GENERATE_CONTENT,
                    Capability.SALES: JarvisIntent.SALES_TASK,
                    Capability.GENERAL: JarvisIntent.DIRECT_ANSWER,
                }
                intent = cap_to_intent.get(plan.capability, intent)
                intent_result["plan"] = plan.model_dump()

                # Smart Clarification Gate: ask only when critical info is missing
                if plan.needs_clarification and plan.clarification_question:
                    self.conversation_memory.save_message(
                        conversation_id, user_id, "assistant", plan.clarification_question,
                        agent_used="jarvis", intent="clarification", metadata={"plan": plan.model_dump()}
                    )
                    return {
                        "response": plan.clarification_question,
                        "intent": "clarification",
                        "agent_used": "jarvis",
                        "conversation_id": conversation_id,
                        "metadata": {"needs_clarification": True, "plan": plan.model_dump()},
                    }

        logger.info(f" Jarvis intent: {intent.value} (confidence: {intent_result['confidence']})")
        
        # Step 4: Build context
        structured_context = self.context_assembler.build_structured_context(user_id, conversation_id)
        # Also keep legacy context for helper agents that expect a single string
        legacy_context = self.context_assembler.build_full_context(user_id, conversation_id)
        
        if status_callback: await status_callback(f"Executing: {intent.value}...")
        
        # Step 5: Route to handler
        try:
            if intent == JarvisIntent.CASUAL_CHAT:
                response, agent_used, metadata = await self._handle_casual(message, structured_context)
            
            elif intent == JarvisIntent.EXECUTE_ACTION:
                response, agent_used, metadata = await self._handle_execute_action(
                    user_id, message, intent_result["details"], conversation_id
                )
            
            elif intent == JarvisIntent.APPROVAL_ACTION:
                response, agent_used, metadata = await self._handle_approval(
                    user_id, message, conversation_id
                )
            
            elif intent == JarvisIntent.GENERATE_CONTENT:
                response, agent_used, metadata = await self._handle_content_generation(
                    user_id, message, intent_result["details"], legacy_context, conversation_id
                )
            
            elif intent == JarvisIntent.SYSTEM_COMMAND:
                response, agent_used, metadata = await self._handle_system_command(
                    user_id, message, legacy_context
                )
                
            elif intent == JarvisIntent.CREATE_SKILL:
                response, agent_used, metadata = await self._handle_create_skill(
                    user_id, message, legacy_context
                )
                
            elif intent == JarvisIntent.SALES_TASK:
                response, agent_used, metadata = await self._handle_lead_generation(
                    user_id, message, legacy_context, conversation_id, status_callback
                )
                
            elif intent == JarvisIntent.OUTREACH_EMAIL:
                response, agent_used, metadata = await self._handle_outreach_email(
                    user_id, message, legacy_context, conversation_id
                )
            
            elif intent == JarvisIntent.ANALYZE_MARKET:
                response, agent_used, metadata = await self._handle_market_research(
                    user_id, message, intent_result["details"], legacy_context, conversation_id, status_callback
                )
                
            elif intent == JarvisIntent.FINANCIAL_QUERY:
                response, agent_used, metadata = await self._handle_future_agent(
                    intent, message, legacy_context
                )
            
            elif intent == JarvisIntent.PROACTIVE_BRIEF:
                response, agent_used, metadata = await self._handle_proactive_brief(
                    user_id, message
                )
            
            elif intent == JarvisIntent.USAGE_STATS:
                response, agent_used, metadata = await self._handle_usage_stats(
                    user_id
                )
            
            else:
                # DIRECT_ANSWER  Jarvis answers from its own knowledge
                response, agent_used, metadata = await self._handle_direct_answer(
                    message, structured_context
                )
        except Exception as e:
            # If we reached here, everything failed.
            if self.simulation_mode:
                history = self.conversation_memory.get_conversation_history(conversation_id)
                return await self._mock_call_ai(intent.value, message, history)
            
            # Formulate detailed help message
            active_providers = []
            if self.anthropic_client: active_providers.append("Anthropic")
            if self.gemini_model: active_providers.append("Gemini")
            if self.groq_client: active_providers.append("Groq")
            
            provider_list = ", ".join(active_providers) if active_providers else "None"
            
            response = (
                "I'm having trouble connecting to my AI brain right now. "
                f"I tried to use {provider_list} but they returned errors or aren't configured. "
                "Please check your API keys in the .env file. "
                "(Tried: Anthropic, Gemini, Groq)"
            )
            agent_used = "jarvis"
            metadata = {"error": str(e)}
        
        # Step 6: Save Jarvis response
        self.conversation_memory.save_message(
            conversation_id, user_id, "assistant", response,
            agent_used=agent_used, intent=intent.value, metadata=metadata
        )
        
        # Step 7: LEARN & GROW (Extract UCP signals asynchronously)
        try:
            from app.services.learning_service import extract_ucp_signals
            # We don't await this to keep the response fast, 
            # but in this environment it's safer to await or fire-and-forget properly
            import asyncio
            asyncio.create_task(extract_ucp_signals(user_id, message, response))
        except Exception as e:
            logger.warning(f"Failed to trigger learning: {e}")
        
        return {
            "response": response,
            "intent": intent.value,
            "agent_used": agent_used,
            "conversation_id": conversation_id,
            "metadata": metadata or {}
        }
        
    async def stream_process_message(self, user_id: str, message: str, conversation_id: Optional[str] = None):
        """Streaming version of process_message that yields status updates."""
        import asyncio
        import json as _json
        
        status_queue = asyncio.Queue()
        
        async def _callback(msg: str):
            await status_queue.put({"type": "status", "message": msg})
            
        async def _run():
            try:
                result = await self.process_message(user_id, message, conversation_id, _callback)
                await status_queue.put({"type": "result", **result})
            except Exception as e:
                logger.error(f"Stream generation error: {e}")
                await status_queue.put({"type": "error", "message": str(e)})
            finally:
                await status_queue.put(None)
                
        asyncio.create_task(_run())
        
        while True:
            item = await status_queue.get()
            if item is None:
                break
            yield _json.dumps(item) + "\n"
    
    # =========================================================================
    # HANDLERS
    # =========================================================================
    
    async def _handle_casual(self, message: str, context: Dict[str, str]) -> tuple:
        """Handle greetings and casual chat as a Co-founder."""
        prompt_config = _load_jarvis_prompt()
        
        # 1. Format the multi-input system prompt
        system_prompt = prompt_config["system_prompt"].format(
            founder_name=context.get("founder_name", "sir/ma'am"),
            ucp_prefix=context.get("ucp_prefix", ""),
            skill_headers=context.get("skill_headers", ""),
            conversation_toon=context.get("conversation_toon", ""),
            episodic_memories=context.get("episodic_memories", "")
        )
        
        # 2. Format the user template
        user_prompt = prompt_config["user_template"].format(
            founder_name=context.get("founder_name", "sir/ma'am"),
            user_message=message
        )
        
        full_prompt = f"{system_prompt}\n\n{user_prompt}\n\nTASK: Respond warmly and concisely as Jarvis. Acknowledge their greeting but be ready for action."
        
        response = await self._call_ai(full_prompt)
        return response, "jarvis", {}
    
    async def _handle_direct_answer(self, message: str, context: Dict[str, str]) -> tuple:
        """Answer business questions as a tireless Co-founder."""
        prompt_config = _load_jarvis_prompt()
        
        # 1. Format the multi-input system prompt
        system_prompt = prompt_config["system_prompt"].format(
            founder_name=context.get("founder_name", "sir/ma'am"),
            ucp_prefix=context.get("ucp_prefix", ""),
            skill_headers=context.get("skill_headers", ""),
            conversation_toon=context.get("conversation_toon", ""),
            episodic_memories=context.get("episodic_memories", "")
        )
        
        # 2. Format the user template
        user_prompt = prompt_config["user_template"].format(
            founder_name=context.get("founder_name", "sir/ma'am"),
            user_message=message
        )
        
        # CRITICAL GUARDRAIL: Prevent the LLM from hallucinating real-world actions
        guardrail = """

CRITICAL RULE  You must NEVER claim to have sent emails, posted to social media,
made phone calls, scheduled meetings, or completed any real-world action. If the user
asks you to DO something real-world (send email, post content, etc.), respond by
explaining that you need to trigger the right agent  NEVER claim you already did it.
Only answer questions and provide advice. Real actions go through dedicated agents.
"""
        full_prompt = f"{system_prompt}{guardrail}\n\n{user_prompt}\n\nTASK: Provide a comprehensive, actionable answer. Be proactive and suggest next steps."
        
        response = await self._call_ai(full_prompt)
        return response, "jarvis", {}
    
    async def _handle_content_generation(
        self, user_id: str, message: str, details: dict, context: str,
        conversation_id: str = None
    ) -> tuple:
        """Delegate content generation to the Marketing Agent and save as pending action."""
        platform = details.get("platform", "linkedin")
        
        try:
            from app.api.endpoints.marketing import get_full_profile
            user_profile = get_full_profile(user_id)

            # ---------- Feature Flag: DeepAgents migration ----------
            from app.config import USE_DEEPAGENTS_MARKETING
            if USE_DEEPAGENTS_MARKETING:
                logger.info("🧪 Routing to DeepMarketingAgent (feature flag ON)")
                from app.deepagents.marketing_agent import deep_marketing_agent
                result = await deep_marketing_agent.generate_post(
                    user_id=user_id,
                    topic=message,
                    platform=platform,
                    user_context=user_profile
                )
            else:
                from app.agents.marketing_agent import MarketingAgent
                agent = MarketingAgent()
                result = await agent.generate_post(
                    user_id=user_id,
                    topic=message,
                    platform=platform,
                    user_context=user_profile
                )
            # --------------------------------------------------------

            
            content = result.get("content", "")
            platform_name = platform.capitalize()
            
            # ========== SAVE AS PENDING ACTION ==========
            # So when user says "post it" / "yes" / "publish", Jarvis can execute
            if conversation_id:
                self._pending_actions[conversation_id] = {
                    "action": "publish",
                    "platform": platform,
                    "content": content,
                    "hashtags": result.get("hashtags", []),
                    "user_id": user_id,
                    "created_at": datetime.now().isoformat()
                }
                logger.info(f" Pending action saved for conversation {conversation_id[:8]}")
            
            response = f""" I've generated a **{platform_name}** post for you:

---

{content}

---

**Hashtags:** {', '.join(result.get('hashtags', []))}
**Authenticity Score:** {result.get('authenticity_score', 0):.0%}

**Ready to execute?** Just say:
-  **"Post it"**  I'll publish it to {platform_name} right now
-  **"Post it on LinkedIn"**  specify a platform
-  **"Edit it"**  I'll refine the content
-  **"Generate another"**  I'll create a new version"""
            
            return response, "marketing_agent", {
                "generated_post": result,
                "platform": platform,
                "pending_action": True
            }
        except Exception as e:
            logger.error(f"Marketing Agent failed: {e}")
            fallback_prompt = f"""You are Jarvis, and the user wants content for {platform}.

{context}

Generate a high-quality {platform} post based on: {message}

Make it authentic to the user's voice and expertise. Include relevant hashtags.
"""
            content = await self._call_ai(fallback_prompt)
            
            # ========== SAVE FALLBACK AS PENDING ACTION ==========
            if conversation_id:
                self._pending_actions[conversation_id] = {
                    "action": "publish",
                    "platform": platform,
                    "content": content,
                    "hashtags": [],
                    "user_id": user_id,
                    "created_at": datetime.now().isoformat()
                }
                logger.info(f" Fallback pending action saved for conversation {conversation_id[:8]}")
            
            response = f""" I've drafted a **{platform.capitalize()}** post for you (fallback mode):

---

{content}

---

**Ready to execute?** Just say:
-  **"Post it"**  I'll publish it to {platform.capitalize()} right now
-  **"Edit it"**  I'll refine the content
-  **"Generate another"**  I'll create a new version"""

            return response, "jarvis_fallback", {"platform": platform, "pending_action": True}
    
    async def _handle_system_command(self, user_id: str, message: str, context: str) -> tuple:
        """Handle system-level commands (show posts, stats, etc.)."""
        try:
            from app.db.database import get_db_connection
            conn = get_db_connection()
            
            msg_lower = message.lower()
            
            if "post" in msg_lower or "content" in msg_lower:
                posts = conn.execute("""
                    SELECT content, platform, status, created_at
                    FROM posts WHERE user_id = ?
                    ORDER BY created_at DESC LIMIT 5
                """, (user_id,)).fetchall()
                conn.close()
                
                if posts:
                    response = " **Your Recent Posts:**\n\n"
                    for i, post in enumerate(posts, 1):
                        status_emoji = "" if post["status"] == "published" else ""
                        response += f"{i}. {status_emoji} **{post['platform'].upper()}**  {post['content'][:100]}...\n"
                    response += "\nWant me to generate more content or edit any of these?"
                else:
                    response = "You don't have any posts yet. Want me to generate your first one? Just tell me the topic and platform! "
                
                return response, "jarvis", {"command": "list_posts"}
            
            conn.close()
            # Generic system info
            return "What would you like to see? I can show you your **recent posts**, **agent status**, or **analytics**.", "jarvis", {}
        except Exception as e:
            return f"I couldn't fetch that data right now. Error: {str(e)[:50]}", "jarvis", {"error": str(e)}

    async def _handle_create_skill(self, user_id: str, message: str, context: str) -> tuple:
        """Dynamically write a new SKILL.md and folder structure to the file system (Self-Evolving Agent).
        
        Uses a DEDICATED Gemini JSON-mode call to guarantee valid JSON output,
        bypassing the general _call_ai method entirely.
        """
        try:
            import google.generativeai as genai
            
            api_key = os.getenv("GOOGLE_API_KEY", "")
            if not api_key:
                return " Cannot create skills without a configured GOOGLE_API_KEY.", "jarvis_meta", {"error": "no_api_key"}
            
            genai.configure(api_key=api_key)
            
            # Dedicated model with JSON-mode FORCED  this is the key fix.
            json_model = genai.GenerativeModel(
                "gemini-2.0-flash",
                generation_config=genai.GenerationConfig(
                    response_mime_type="application/json"
                )
            )
            
            prompt = f"""You are Jarvis, an AI orchestrator. The user wants to teach you a new skill.

USER REQUEST: {message}

Return a JSON object with exactly these 4 keys:
- "category": one lowercase word (e.g. "research", "outreach", "marketing", "finance")
- "skill_name": lowercase_underscore name (e.g. "competitor_intelligence")
- "description": one sentence summary
- "sop_steps": a list of strings, each being one step of the SOP procedure"""

            # Retry with backoff to handle Gemini rate limits (429 errors)
            import asyncio as _asyncio
            max_retries = 3
            response = None
            for attempt in range(max_retries):
                try:
                    response = await json_model.generate_content_async(prompt)
                    break  # Success  exit retry loop
                except Exception as api_err:
                    err_str = str(api_err)
                    if "429" in err_str or "quota" in err_str.lower() or "retry" in err_str.lower():
                        wait_time = 5 * (attempt + 1)  # 5s, 10s, 15s
                        logger.warning(f" Gemini rate limited (attempt {attempt+1}/{max_retries}). Waiting {wait_time}s...")
                        await _asyncio.sleep(wait_time)
                    else:
                        raise  # Non-rate-limit error  re-raise immediately
            
            # Parse the Gemini response if available
            skill_data = None
            if response and response.text:
                skill_data = json.loads(response.text)
            
            # ---- GROQ FALLBACK if Gemini failed ----
            if skill_data is None:
                logger.warning(" Gemini failed for create_skill. Trying Groq fallback...")
                groq_key = os.getenv("GROQ_API_KEY", "")
                if groq_key:
                    try:
                        from groq import AsyncGroq
                        groq = AsyncGroq(api_key=groq_key)
                        groq_resp = await groq.chat.completions.create(
                            model="openai/gpt-oss-120b",
                            messages=[
                                {"role": "system", "content": "You are a JSON generator. Return ONLY valid JSON, no markdown, no explanation."},
                                {"role": "user", "content": prompt}
                            ],
                            max_tokens=1000,
                            temperature=0.5
                        )
                        raw_text = groq_resp.choices[0].message.content.strip()
                        # Clean any markdown wrapping
                        if raw_text.startswith("```"):
                            raw_text = raw_text.split("\n", 1)[1] if "\n" in raw_text else raw_text[3:]
                        if raw_text.endswith("```"):
                            raw_text = raw_text[:-3].strip()
                        start = raw_text.find("{")
                        end = raw_text.rfind("}")
                        if start != -1 and end != -1:
                            raw_text = raw_text[start:end+1]
                        skill_data = json.loads(raw_text)
                        logger.info(" Groq fallback succeeded for create_skill")
                    except Exception as groq_err:
                        logger.error(f" Groq fallback also failed: {groq_err}")
            
            if skill_data is None:
                return " Both AI providers are unavailable right now. Please try again in a minute.", "jarvis_meta", {"error": "all_providers_failed"}
            
            category = skill_data.get("category", "general").replace(" ", "_").lower()
            skill_name = skill_data.get("skill_name", "new_skill").replace(" ", "_").lower()
            description = skill_data.get("description", "A custom user-defined skill.")
            sop_steps = skill_data.get("sop_steps", [])
            
            # Build the SOP markdown from the list of steps
            sop_md = "\n".join(f"{i+1}. {step}" for i, step in enumerate(sop_steps)) if sop_steps else "No SOP provided."
            
            # File System Operations
            skills_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills")
            skill_path = os.path.join(skills_dir, category, skill_name)
            scripts_path = os.path.join(skill_path, "scripts")
            
            os.makedirs(scripts_path, exist_ok=True)
            
            skill_md_content = (
                f"---\n"
                f"description: {description}\n"
                f"---\n\n"
                f"# {skill_name.replace('_', ' ').title()}\n\n"
                f"## Purpose\n{description}\n\n"
                f"## Standard Operating Procedure\n{sop_md}\n\n"
                f"## Scripts\nPlace executable Python scripts in the `scripts/` sub-folder.\n"
            )
            
            with open(os.path.join(skill_path, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write(skill_md_content)
            
            logger.info(f" New skill created: skills/{category}/{skill_name}/SKILL.md")
                
            response_msg = (
                f" **Procedural Memory Updated!**\n\n"
                f"I have learned the new **{skill_name.replace('_', ' ').title()}** skill.\n\n"
                f" Saved to `skills/{category}/{skill_name}/SKILL.md`\n"
                f" **{len(sop_steps)} SOP steps** recorded\n"
                f" `scripts/` folder ready for executable Python scripts\n\n"
                f"The next time you ask me to do this, I will dynamically read those instructions and execute them."
            )
            return response_msg, "jarvis_meta", {"skill_created": f"{category}/{skill_name}"}
            
        except Exception as e:
            logger.error(f"Failed to save new skill: {e}")
            return f"I tried to learn that skill but ran into an error: {str(e)[:150]}", "jarvis_meta", {"error": str(e)}

    async def _handle_lead_generation(self, user_id: str, message: str, context: str, conversation_id: str = None, status_callback=None) -> tuple:
        """Handle lead generation (Sales tasks) — routes to DeepSalesAgent or legacy."""
        try:
            # ---------- Feature Flag: DeepAgents migration ----------
            from app.config import USE_DEEPAGENTS_SALES
            if USE_DEEPAGENTS_SALES:
                return await self._handle_lead_generation_deep(
                    user_id, message, context, conversation_id, status_callback
                )
            # --------------------------------------------------------

            # ============= LEGACY PATH (kept for rollback) =============
            from app.agents.skill_library import execute_skill_script
            import json as _json
            import asyncio
            
            if status_callback: await status_callback("Extracting target ICP parameters...")
            
            # Step 1: Use AI to extract a SHARP search query
            extract_prompt = f"""Extract the ideal search query from this lead generation request.
Preserve specificity  keep geography, industry, stage, and niche details.
Append "founder CEO" to the end so we find actual people, not just companies.

Return ONLY the raw query string. No quotes, no markdown, no explanation.

Examples: 
"Find me leads of fastest growing AI startups in India" -> fastest growing AI startups in India founder CEO
"Get leads for HR tech companies in Europe" -> HR tech companies in Europe founder CEO
"B2B SaaS founders in San Francisco" -> B2B SaaS startups San Francisco founder CEO

User request: \"{message}\"
"""
            query = await self._call_ai(extract_prompt)
            query = query.strip().strip('"').strip("'")
            
            logger.info(f" Lead Gen V2: Starting Deep Research for: [{query}]")
            
            # ACP: Jarvis  Sales Agent handoff
            correlation_id = str(uuid.uuid4())
            ACPRouter.create_handoff(
                from_agent=AgentRole.JARVIS.value,
                to_agent=AgentRole.SALES.value,
                payload={"query": query, "max_results": 5},
                correlation_id=correlation_id
            )
            
            if status_callback: await status_callback(f"Running Agentic Deep Research for '{query}'...")
            
            import asyncio
            research_out = await asyncio.to_thread(
                execute_skill_script, 
                "lead_generation", "find_founders", "deep_research_leads.py", 
                ["--query", query, "--max_results", "5"]
            )
            
            def _extract_json_block(text):
                import re
                try:
                    matches = list(re.finditer(r'\{.*\}|\[.*\]', text, re.DOTALL))
                    if matches:
                        return _json.loads(matches[-1].group(0))
                    return _json.loads(text)
                except Exception:
                    return None

            research_data = _extract_json_block(research_out)
            if not research_data:
                logger.error(f"Failed to parse research output: {research_out}")
                return "I ran into a problem running the deep research tool. Please try again.", "sales_agent", {}
            
            leads = research_data.get("leads", [])
            
            if not leads:
                return f"I couldn't find any high-quality leads for '{query}'. Could you try a broader search?", "sales_agent", {}
                
            if status_callback: await status_callback(f"Successfully vetted {len(leads)} leads. Formatting contact cards...")
                
            processed_leads = []
            
            def _extract_json(text):
                import re
                try:
                    matches = list(re.finditer(r'\{.*\}|\[.*\]', text, re.DOTALL))
                    if matches:
                        return _json.loads(matches[-1].group(0))
                    return _json.loads(text)
                except Exception:
                    return None

            for lead in leads:
                try:
                    save_out = execute_skill_script("lead_generation", "find_founders", "save_to_memory.py", [
                        "--user_id", user_id,
                        "--name", lead.get("name", "Unknown"),
                        "--email", lead.get("email", "") or "",
                        "--company", lead.get("company", "Unknown"),
                        "--role", lead.get("role", "Founder"),
                        "--summary", lead.get("summary", ""),
                        "--news", lead.get("recent_news", ""),
                        "--linkedin_url", lead.get("linkedin_url", "") or "",
                        "--tech_stack", ", ".join(lead.get("tech_stack", [])),
                        "--hiring_signals", ", ".join(lead.get("hiring_signals", [])),
                        "--market_position", lead.get("market_position", "Unknown")
                    ])
                    
                    save_data = _extract_json(save_out)
                    
                    if save_data and save_data.get("prospect"):
                        processed_leads.append({
                            "prospect_id": save_data["prospect"].get("id"),
                            "lead_data": lead,
                            "save_data": save_data
                        })
                except Exception as e:
                    logger.warning(f"Failed to save lead to memory: {e}")

            if not processed_leads:
                return f" No high-quality, verified leads found for '{query}'. Please try a broader search.", "sales_agent", {}

            ACPRouter.create_response(
                from_agent=AgentRole.SALES.value,
                to_agent=AgentRole.JARVIS.value,
                payload={"leads_found": len(processed_leads)},
                correlation_id=correlation_id
            )

            response, prospect_ids = self._format_lead_response(query, processed_leads)

            # Proof-to-Pay: record verified prospects with valid source evidence
            try:
                from app.services.proof_to_pay import ProofToPayEngine
                for pl in processed_leads:
                    ld = pl.get("lead_data", {})
                    src = (ld.get("linkedin_url") or ld.get("website") or (ld.get("evidence_sources") or [""])[0] or "").strip()
                    fp = f"{ld.get('company', '').lower()}:{ld.get('name', '').lower()}"
                    ProofToPayEngine.record_execution(
                        user_id=user_id,
                        agent_name="ProspectingAgent",
                        action_type="prospect_discovery",
                        task_description=f"Discovered prospect {ld.get('name', 'Unknown')} at {ld.get('company', 'Unknown')}",
                        success=True,
                        authorized=True,
                        evidence_reference=src,
                        idempotency_key=f"p2p_prospect_{user_id}_{pl.get('prospect_id') or uuid.uuid4().hex[:8]}",
                        correlation_id=correlation_id,
                        dedup_fingerprint=fp,
                        metadata={"company": ld.get("company", ""), "role": ld.get("role", "")},
                    )
            except Exception as p2p_err:
                logger.warning(f"Proof-to-Pay prospect billing skipped: {p2p_err}")

            if conversation_id:
                self._pending_actions[f"{conversation_id}_leadgen"] = {
                    "action": "trigger_lead_handoff",
                    "prospect_ids": ",".join(str(pid) for pid in prospect_ids if pid),
                    "user_id": user_id,
                    "created_at": str(datetime.now())
                }
            
            return response, "sales_agent", {"prospects": processed_leads}
            
        except Exception as e:
            logger.error(f"V2 Lead gen pipeline failed: {e}", exc_info=True)
            return f"I encountered an error running the lead generation: {str(e)[:150]}", "sales_agent", {"error": str(e)}

    async def _handle_lead_generation_deep(
        self, user_id: str, message: str, context: str,
        conversation_id: str = None, status_callback=None
    ) -> tuple:
        """Handle lead generation via the new DeepSalesAgent (Phase 3)."""
        logger.info("🧪 Routing to DeepSalesAgent (feature flag ON)")

        from app.deepagents.sales_agent import deep_sales_agent

        # Enrich anaphoric queries from prior market research
        if conversation_id and f"{conversation_id}_market_research" in self._pending_actions:
            mr_info = self._pending_actions.get(f"{conversation_id}_market_research", {})
            prior_query = mr_info.get("query", "")
            if prior_query and any(w in message.lower() for w in ["them", "these", "those", "the startups", "the companies", "found"]):
                message = f"Find startup founders and executive leads for: {prior_query}"
                logger.info(f"Enriched lead gen query with prior market research: {message}")

        # ACP: Jarvis → Sales Agent handoff
        correlation_id = str(uuid.uuid4())
        ACPRouter.create_handoff(
            from_agent=AgentRole.JARVIS.value,
            to_agent=AgentRole.SALES.value,
            payload={"message": message, "max_results": 5},
            correlation_id=correlation_id
        )

        result = await deep_sales_agent.generate_leads(
            user_id=user_id,
            message=message,
            max_results=5,
            status_callback=status_callback,
        )

        if not result.leads:
            if getattr(result, "error", None):
                return (
                    f"⚠️ **Web Search Quota / Service Notice**\n\n"
                    f"Encountered an issue with the search provider: `{result.error}`.\n\n"
                    f"Please verify your Tavily API credits in your dashboard or check your `.env` configuration.",
                    "sales_agent",
                    {"error": result.error}
                )
            return (
                f"I couldn't find any high-quality leads for '{result.query}'. "
                f"Could you try a broader search?",
                "sales_agent", {}
            )

        # ACP: Sales Agent → Jarvis response
        ACPRouter.create_response(
            from_agent=AgentRole.SALES.value,
            to_agent=AgentRole.JARVIS.value,
            payload={"leads_found": result.total_saved},
            correlation_id=correlation_id
        )

        # Convert ProcessedLead objects to legacy dict format for the formatter
        processed_leads = []
        for pl in result.leads:
            processed_leads.append({
                "prospect_id": pl.prospect_id,
                "lead_data": pl.lead_data.model_dump(),
                "save_data": pl.save_data,
            })

        response, prospect_ids = self._format_lead_response(result.query, processed_leads)

        # Proof-to-Pay: record verified deep prospects with valid source evidence
        try:
            from app.services.proof_to_pay import ProofToPayEngine
            for pl in processed_leads:
                ld = pl.get("lead_data", {})
                ev_list = ld.get("evidence_sources") or []
                src = (ld.get("linkedin_url") or ld.get("website") or (ev_list[0] if ev_list else "") or "").strip()
                fp = f"{ld.get('company', '').lower()}:{ld.get('name', '').lower()}"
                ProofToPayEngine.record_execution(
                    user_id=user_id,
                    agent_name="DeepSalesAgent",
                    action_type="prospect_discovery",
                    task_description=f"Discovered prospect {ld.get('name', 'Unknown')} at {ld.get('company', 'Unknown')}",
                    success=True,
                    authorized=True,
                    evidence_reference=src,
                    idempotency_key=f"p2p_prospect_{user_id}_{pl.get('prospect_id') or uuid.uuid4().hex[:8]}",
                    correlation_id=correlation_id,
                    dedup_fingerprint=fp,
                    metadata={"company": ld.get("company", ""), "role": ld.get("role", "")},
                )
        except Exception as p2p_err:
            logger.warning(f"Proof-to-Pay deep prospect billing skipped: {p2p_err}")

        # Build the ArtifactMetadata payload
        top_prospects_preview = []
        for pl in processed_leads[:5]:
            lead = pl["lead_data"]
            quality = lead.get("quality_score", 0)
            fit_justification = f"Fit: {'High' if quality >= 85 else 'Medium'} ({quality}/100) — {lead.get('why_selected', '')}"
            top_prospects_preview.append({
                "name": lead.get("name", "Unknown"),
                "company": lead.get("company", "Unknown"),
                "role": lead.get("role", "Founder"),
                "fit_justification": fit_justification,
                "evidence": lead.get("evidence_sources", [])
            })

        metadata = {
            "artifact_type": "prospects",
            "task_id": f"FO-{hash(result.query) % 100000:05d}",
            "stats": {
                "total_found": result.total_found,
                "verified_count": result.total_vetted,
                "outreach_ready": result.total_saved
            },
            "top_prospects": top_prospects_preview,
            "actions": [
                {"label": f"View {result.total_saved} Prospects", "action": "view_prospects"},
                {"label": "Review Outreach Drafts", "action": "review_outreach"}
            ],
            "prospects": processed_leads # Keep original for backwards compatibility
        }

        if conversation_id:
            self._pending_actions[f"{conversation_id}_leadgen"] = {
                "action": "trigger_lead_handoff",
                "prospect_ids": ",".join(str(pid) for pid in prospect_ids if pid),
                "user_id": user_id,
                "created_at": str(datetime.now())
            }

        return response, "sales_agent", metadata

    @staticmethod
    def _clean_display_text(text: str, max_len: int = 200) -> str:
        """Strip table artifacts, pipe chars, and truncate to clean sentences."""
        if not text:
            return ""
        import re as _re
        # Strip markdown table rows (lines that are mostly pipes and dashes)
        text = _re.sub(r'[\|\t]+', ' ', text)
        text = _re.sub(r'\s*-{3,}\s*', ' ', text)
        # Collapse multiple spaces
        text = _re.sub(r'\s{2,}', ' ', text).strip()
        # Truncate to last complete sentence within max_len
        if len(text) > max_len:
            cut = text[:max_len]
            last_period = max(cut.rfind('.'), cut.rfind('!'), cut.rfind('?'))
            if last_period > 40:
                text = cut[:last_period + 1]
            else:
                text = cut.rstrip() + "…"
        return text

    def _format_lead_response(self, query: str, processed_leads: list) -> tuple:
        """
        Format processed leads into an evidence-backed markdown response for the chat UI.
        Returns (response_string, prospect_ids_list).
        Shared by both legacy and DeepAgent paths for consistency.
        
        V3: Shows verification badges, provenance, identity confidence, and why-selected reasoning.
        """
        response = f"🎯 **{len(processed_leads)} Verified Leads for *\"{query}\"***\n\n"

        # Summary table
        response += "| # | Founder | Company | Why they match | Contact |\n"
        response += "|---|---------|---------|----------------|--------|\n"
        for index, item in enumerate(processed_leads, 1):
            l = item["lead_data"]
            name = l.get("name", "Unknown")
            company = l.get("company", "Unknown")
            role = l.get("role", "Founder")
            why = l.get("why_selected", "")[:60]
            if not why:
                why = f"{role} at {company}"

            contact_badges = []
            if l.get("linkedin_url"):
                li_verified = l.get("linkedin_verified", False)
                contact_badges.append("LinkedIn " + ("✓" if li_verified else "⚠"))
            if l.get("email"):
                em_verified = l.get("email_status") == "verified"
                contact_badges.append("Email " + ("✓" if em_verified else "⚠"))
            if l.get("twitter_handle"):
                tw_verified = l.get("twitter_verified", False)
                contact_badges.append("X " + ("✓" if tw_verified else "⚠"))
            contact_str = ", ".join(contact_badges) if contact_badges else "—"

            response += f"| {index} | {name} | {company} | {why} | {contact_str} |\n"
        
        response += "\n"

        # Detailed cards
        prospect_ids = []
        for index, item in enumerate(processed_leads, 1):
            l = item["lead_data"]
            p_id = item["prospect_id"]
            prospect_ids.append(p_id)
            
            quality = l.get("quality_score", 0)
            identity_conf = l.get("identity_confidence", 0.0)
            confidence_pct = int(identity_conf * 100) if identity_conf else quality
            
            response += f"---\n\n"
            response += f"### {index}. {l.get('name', 'Unknown')}  *{l.get('role', 'Founder')}*\n"
            response += f"🏢 **{l.get('company', 'Unknown')}**"
            if l.get("industry") and l["industry"] != "Unknown":
                response += f"  ·  {l['industry']}"
            if l.get("location") and l["location"] != "Unknown":
                response += f"  ·  📍 {l['location']}"
            response += f"\n\n"
            
            # Why selected (the key differentiator)
            why_selected = l.get("why_selected", "")
            if why_selected:
                response += f"**Why selected:** {why_selected}\n\n"
            
            # Verified contact section
            response += "**Verified Contact:**\n"
            if l.get("email"):
                em_verified = l.get("email_status") == "verified"
                badge = "✓ Verified" if em_verified else "⚠ Unverified"
                response += f"  📧 Email: {l['email']} — {badge}\n"
            else:
                response += f"  📧 Email: *Not found*\n"
            
            if l.get("linkedin_url"):
                li_verified = l.get("linkedin_verified", False)
                badge = "✓ Verified" if li_verified else "⚠ Unverified"
                slug = l['linkedin_url'].split('/in/')[-1].rstrip('/') if '/in/' in l['linkedin_url'] else 'Profile'
                response += f"  🔗 LinkedIn: [{slug}]({l['linkedin_url']}) — {badge}\n"
            
            if l.get("twitter_handle"):
                tw_verified = l.get("twitter_verified", False)
                badge = "✓ Verified" if tw_verified else "⚠ Unverified"
                response += f"  🐦 X: {l['twitter_handle']} — {badge}\n"
            
            response += f"\n"
            
            # Company description
            clean_summary = self._clean_display_text(l.get("summary", ""), 250)
            if clean_summary and len(clean_summary) > 10:
                response += f"> {clean_summary}\n\n"
            
            # Recent news
            clean_news = self._clean_display_text(l.get("recent_news", ""), 200)
            if clean_news and clean_news not in ("None", "None found", ""):
                response += f"📰 *{clean_news}*\n\n"

            # Evidence sources
            evidence = l.get("evidence_sources", [])
            if evidence:
                response += f"**Evidence:** "
                source_links = []
                for src in evidence[:3]:
                    if src and "://" in src:
                        domain = src.split("://")[1].split("/")[0].replace("www.", "")
                        source_links.append(f"[{domain}]({src})")
                    elif src:
                        source_links.append(src)
                response += " · ".join(source_links) + "\n"
            
            response += f"**Confidence: {confidence_pct}%**\n\n"
            
        response += "---\n\n"
        response += "✅ Saved to Prospects. Next: **\"Draft emails\"** or **\"Connect on LinkedIn\"**"
        
        return response, prospect_ids

    def _audit_company_knowledge(self, user_id: str, message: str, history: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Inspect CompanyBrain + Memories to see what real product/traction/fundraise facts exist
        before writing a detailed pitch or company brief. Never invents missing facts.
        """
        known_summary: List[str] = []
        missing_questions: List[str] = []
        try:
            from app.intelligence.company_brain import CompanyBrainService
            brain = CompanyBrainService.get_all_data(user_id)
        except Exception:
            brain = {}

        profile = brain.get("profile") or {}
        products = brain.get("products") or []
        case_studies = brain.get("case_studies") or []

        # Combine history + current message to see if user already supplied facts in chat
        user_corpus = " ".join(
            str(m.get("content", "")) for m in (history or []) if m.get("role") == "user"
        ) + " " + (message or "")
        corp_low = user_corpus.lower()

        has_product_detail = bool(products and any(p.get("description") or p.get("value_prop") for p in products)) or bool(profile.get("mission"))
        has_traction = bool(case_studies) or bool(re.search(r"\b(\d+\s*(?:users?|customers?|waitlist|mrr|arr|revenue)|pre-revenue|beta|mvp|live\s+product|still\s+an\s+idea)\b", corp_low))
        is_investment = bool(re.search(r"\b(invest|investor|fundrais|angel|raise|raising|seed|round|cap\s*table)\b", corp_low))
        has_raise_terms = bool(re.search(r"(\$\d+|raising\s+\d+|valuation|safe\b|round\s+of)", corp_low))
        has_link = bool(re.search(r"https?://\S+|\b\S+\.(?:com|ai|io|app|co)\b", corp_low))

        if profile.get("name"):
            known_summary.append(f"{profile.get('name')} ({profile.get('mission') or profile.get('industry') or 'AI startup'})")
        if products:
            p0 = products[0]
            known_summary.append(p0.get("value_prop") or p0.get("description") or p0.get("name", ""))

        if not has_product_detail:
            missing_questions.append("What it does today in one line — and what actually runs right now (live product, demo, or still early)?")
        if not has_traction:
            missing_questions.append("Who it's for and current traction (users, waitlist, or revenue — zero is totally fine, I just won't invent it).")
        if is_investment and not has_raise_terms:
            missing_questions.append("How much are you raising (if raising now) and what does it unlock?")
        if not has_link:
            missing_questions.append("Who is building it with you, and is there a live link or demo to point to?")

        return {
            "known_text": "; ".join(k for k in known_summary if k) or "only the product name",
            "missing_questions": missing_questions,
            "is_investment": is_investment,
            "needs_facts": len(missing_questions) >= 2,
        }

    async def _handle_conversational_outreach(
        self, user_id: str, message: str, context: str, conversation_id: Optional[str] = None
    ) -> Optional[tuple]:
        """
        Instinct-style conversational outreach handler for single-target outreach,
        knowledge-gap checks, route audits ('mail him'), and natural social/email drafting.
        Returns None for multi-prospect bulk outreach so _handle_outreach_email_deep handles bulk.
        """
        from app.core.goal_parser import extract_target_from_goal
        from app.intelligence.contact_discovery import ContactDiscoveryEngine
        from app.services.email_outreach_service import ApprovalQueue
        import json as _json

        history = self.conversation_memory.get_conversation_history(conversation_id, limit=12) if conversation_id else []
        outreach_ctx = self._outreach_contexts.get(conversation_id) if conversation_id else None

        msg_low = message.lower().strip()
        is_bulk = bool(re.search(r"\b(all\s+of\s+them|them\s+all|all\s+\d+|first\s+\d+|those\s+founders|these\s+leads|draft\s+emails)\b", msg_low))
        if is_bulk:
            return None

        # 1. Resolve target person & company (from current message, active outreach_ctx, or conversation history)
        extracted = extract_target_from_goal(message)
        person_name = extracted.get("person_name", "").strip()
        company_name = extracted.get("company_name", "").strip()
        explicit_email = extracted.get("recipient_email", "").strip()

        if not person_name and outreach_ctx:
            person_name = outreach_ctx.get("person", "")
            company_name = company_name or outreach_ctx.get("company", "")

        if not person_name and history:
            # Scan recent user messages for target person
            for m in reversed(history[-6:]):
                if m.get("role") == "user":
                    prev_ext = extract_target_from_goal(m.get("content", ""))
                    if prev_ext.get("person_name"):
                        person_name = prev_ext["person_name"]
                        company_name = company_name or prev_ext.get("company_name", "")
                        break

        if not person_name and not company_name and not explicit_email:
            return None

        # 2. Detect explicit directives in user message
        email_only_query = bool(re.match(r"^(?:just\s+)?(?:mail|email)\s+(?:him|her|them)|^(?:find|check|get)\s+(?:his|her|their)\s+email", msg_low))
        pivot_or_personal_note = bool(re.search(r"\b(leave\s+it|skip|just\s+send|tell\s+him|tell\s+her|ask\s+him|ask\s+her|motivat|almanack|book|india)\b", msg_low))
        wants_detailed_pitch = bool(re.search(r"\b(detailed\s+brief|brief\s+of|pitch|invest\s+(?:in|on)|fundrais|deck)\b", msg_low)) and not pivot_or_personal_note
        is_answering_brief = bool(outreach_ctx and outreach_ctx.get("awaiting") == "brief_facts" and not email_only_query)

        # 3. Discover real contact routes (cached in outreach_ctx if same person, unless user explicitly asks to check email)
        cached_omni = outreach_ctx.get("omni") if (outreach_ctx and outreach_ctx.get("person") == person_name and not email_only_query) else None
        if cached_omni and not explicit_email:
            omni_dict = cached_omni
        else:
            import asyncio as _asyncio
            try:
                omni = await _asyncio.wait_for(
                    ContactDiscoveryEngine.discover_omnichannel(
                        person_name=person_name,
                        company_name=company_name,
                        explicit_email=explicit_email,
                    ),
                    timeout=12.0,
                )
                omni_dict = omni.model_dump()
            except Exception as disc_err:
                logger.warning(f"Omnichannel discovery timed out or failed: {disc_err}")
                omni_dict = {
                    "discovered_email": explicit_email or "",
                    "is_usable": bool(explicit_email),
                    "recommended_channel": "email" if explicit_email else "none",
                    "channels": {"email": {"channel": "email", "available": bool(explicit_email), "value": explicit_email or ""}},
                    "email_candidates": [],
                }

        # 4. Knowledge Audit before inventing a detailed pitch / brief
        if wants_detailed_pitch and not is_answering_brief:
            audit = self._audit_company_knowledge(user_id, message, history)
            if audit["needs_facts"]:
                if conversation_id:
                    self._outreach_contexts[conversation_id] = {
                        "person": person_name,
                        "company": company_name,
                        "goal": message,
                        "awaiting": "brief_facts",
                        "omni": omni_dict,
                    }
                qs = "\n".join(f"{idx+1}. {q}" for idx, q in enumerate(audit["missing_questions"]))
                x_ch = omni_dict.get("channels", {}).get("x", {})
                li_ch = omni_dict.get("channels", {}).get("linkedin", {})
                route_note = ""
                if x_ch.get("available"):
                    route_note = f"I'm checking how **{person_name}** actually takes inbound messages — their active public channel is **X ({x_ch.get('handle') or x_ch.get('value')})**."
                elif li_ch.get("available"):
                    route_note = f"I'm checking contact routes for **{person_name}** — found LinkedIn ({li_ch.get('value')})."
                else:
                    route_note = f"I'm also checking how **{person_name}** actually takes inbound messages before sending anything."

                reply = (
                    f"Happy to write it. Two things first, because a brief is only worth sending if it's true: "
                    f"right now all I have is **{audit['known_text']}**, and nothing verified about stage, users, or what actually runs.\n\n"
                    f"Send me these:\n{qs}\n\n"
                    f"**On the route:** {route_note} Nothing goes out until you've read the exact words — or if you'd rather send a shorter note instead, just tell me what to say."
                )
                return reply, "jarvis", {"needs_clarification": True, "omnichannel": omni_dict}

        # 5. Honest Email Route Audit when user says "mail him" / "email him" without supplying an email
        if email_only_query and not explicit_email:
            direct_email = omni_dict.get("discovered_email") if omni_dict.get("is_usable") else ""
            candidates = omni_dict.get("email_candidates") or []
            x_ch = omni_dict.get("channels", {}).get("x", {})
            sub_ch = omni_dict.get("channels", {}).get("substack", {})
            li_ch = omni_dict.get("channels", {}).get("linkedin", {})

            if not direct_email:
                if conversation_id:
                    self._outreach_contexts[conversation_id] = {
                        "person": person_name,
                        "company": company_name,
                        "goal": outreach_ctx.get("goal", message) if outreach_ctx else message,
                        "awaiting": "route_choice",
                        "omni": omni_dict,
                    }
                lines = [f"Checked properly, and the honest answer is that **{person_name}** doesn't publish a verified personal contact email anywhere they directly control."]
                if candidates:
                    lines.append("\n**What actually exists publicly:**")
                    for c in candidates[:4]:
                        lines.append(f"- `{c['email']}` — {c['note']}")
                alt_routes = []
                if x_ch.get("available"):
                    alt_routes.append(f"a short public reply or DM on **X ({x_ch.get('handle') or x_ch.get('value')})**")
                if sub_ch.get("available"):
                    alt_routes.append(f"replying on **Substack ({sub_ch.get('value')})**")
                if li_ch.get("available"):
                    alt_routes.append(f"**LinkedIn ({li_ch.get('value')})**")
                if alt_routes:
                    lines.append(f"\n**The routes that actually reach {person_name}:** {' or '.join(alt_routes)}.")
                lines.append("\nWhich route do you want (or reply with an email address if you want me to send to one)? I'll write it for that exact route and you read it before anything goes.")

                actions = [{"label": "Use X", "action": "use_x"}] if x_ch.get("available") else []
                if x_ch.get("value"):
                    actions.append({"label": f"Open X ({x_ch.get('handle', 'Profile')})", "action": f"open_url:{x_ch['value']}"})
                return "\n".join(lines), "jarvis", {"omnichannel": omni_dict, "suggested_actions": actions}

        # 6. Determine target channel & draft natural, high-agency copy
        rec_channel = omni_dict.get("recommended_channel", "none")
        if explicit_email or (omni_dict.get("is_usable") and omni_dict.get("discovered_email")):
            target_channel = "email"
            final_email = explicit_email or omni_dict.get("discovered_email", "")
        elif re.search(r"\b(use\s+x|on\s+x|twitter|dm)\b", msg_low) and omni_dict.get("channels", {}).get("x", {}).get("available"):
            target_channel = "x"
            final_email = ""
        elif re.search(r"\blinkedin\b", msg_low) and omni_dict.get("channels", {}).get("linkedin", {}).get("available"):
            target_channel = "linkedin"
            final_email = ""
        else:
            target_channel = rec_channel if rec_channel != "none" else "x"
            final_email = ""

        # Build clean message prompt respecting exact user directive + conversation facts
        recent_turns = "\n".join(
            f"{m.get('role', 'user')}: {str(m.get('content', ''))[:400]}" for m in history[-6:]
        )
        channel_spec = {
            "x": "Write a natural, warm, concise X message / DM (2-3 sentences, max 280 chars). Zero buzzwords, zero invented pitches if the user only asked for a personal note.",
            "linkedin": "Write a crisp LinkedIn note under 280 characters. Natural and peer-to-peer.",
            "email": "Write a clear, high-conviction email (with Subject and Body) grounded strictly in facts the user provided or verified research. Zero placeholders.",
        }.get(target_channel, "Write a concise, natural, human message (2-4 sentences). Zero placeholders or invented facts.")

        draft_prompt = (
            f"You are Jarvis, drafting an outreach message to {person_name}"
            f"{f' ({company_name})' if company_name and company_name.lower() != person_name.lower() else ''}.\n"
            f"Channel: {target_channel}\n"
            f"Channel rules: {channel_spec}\n\n"
            f"RECENT CONVERSATION:\n{recent_turns}\n\n"
            f"LATEST USER DIRECTIVE: {message}\n\n"
            f"CRITICAL RULES:\n"
            f"- Follow the user's LATEST directive faithfully (if they pivoted to a personal appreciation note or a specific question, ONLY include what they asked for—do NOT inject an unsolicited product pitch).\n"
            f"- NEVER invent metrics, funding, traction, or placeholders like [First Name].\n"
            f"Return ONLY valid JSON: {{\"subject\": \"...\", \"body\": \"...\"}}"
        )

        import asyncio as _asyncio_draft
        try:
            raw_draft = await _asyncio_draft.wait_for(self._call_ai(draft_prompt), timeout=20.0)
        except Exception as draft_err:
            logger.warning(f"Conversational draft AI timeout/error: {draft_err}")
            raw_draft = ""
        subject_txt = f"Note for {person_name}"
        body_txt = ""
        m_json = re.search(r"\{.*\}", str(raw_draft), re.DOTALL)
        if m_json:
            try:
                parsed_d = _json.loads(m_json.group(0))
                subject_txt = str(parsed_d.get("subject") or subject_txt).strip()
                body_txt = str(parsed_d.get("body") or "").strip()
            except Exception:
                pass
        if not body_txt:
            body_txt = str(raw_draft).strip()

        if conversation_id:
            self._outreach_contexts[conversation_id] = {
                "person": person_name,
                "company": company_name,
                "goal": message,
                "awaiting": None,
                "omni": omni_dict,
                "last_draft": {"subject": subject_txt, "body": body_txt, "channel": target_channel},
            }

        if target_channel == "email" and final_email:
            # Queue real email draft for ATXP approval / "Send it"
            queue_res = ApprovalQueue.add_draft(
                user_id=user_id,
                draft_data={
                    "company_name": company_name or person_name,
                    "person_name": person_name,
                    "subject": subject_txt,
                    "body": body_txt,
                    "recipient_email": final_email,
                },
                campaign_id=None,
                prospect_id=None,
            )
            draft_id = queue_res.get("draft_id", "")
            if conversation_id:
                # Clear any stale pending actions for this conversation so "Send it" never hits old actions
                for old_k in [k for k in list(self._pending_actions.keys()) if k == conversation_id or str(k).startswith(f"{conversation_id}_")]:
                    if not str(old_k).endswith(("_market_research", "_leadgen")):
                        del self._pending_actions[old_k]
                self._pending_actions[f"{conversation_id}_0"] = {
                    "action": "send_email",
                    "draft_id": draft_id,
                    "recipient_email": final_email,
                    "subject": subject_txt,
                    "body": body_txt,
                    "user_id": user_id,
                    "created_at": datetime.now().isoformat(),
                }
            reply = (
                f"Here's the email for **{person_name}** (`{final_email}`):\n\n"
                f"**Subject:** {subject_txt}\n\n"
                f"{body_txt}\n\n"
                f"---\n"
                f"Say **\"Send it\"** to send automatically from your connected mailbox, or tell me what to adjust."
            )
            return reply, "email_outreach_agent", {
                "omnichannel": omni_dict,
                "copy_text": f"Subject: {subject_txt}\n\n{body_txt}",
                "suggested_actions": [
                    {"label": "Send Email", "action": "send_emails"},
                    {"label": "Copy Message", "action": "copy_message"},
                ],
            }

        # Social / Non-email route (e.g. X @naval) — honest integration & reachability note
        ch_obj = omni_dict.get("channels", {}).get(target_channel, {})
        handle_or_url = ch_obj.get("handle") or ch_obj.get("value") or person_name
        profile_url = ch_obj.get("value", "")

        if target_channel == "x":
            route_guidance = (
                f"**One thing on sending it:** Your X account isn't connected for direct DM from here, so this goes from your side. "
                f"A DM to **{handle_or_url}** works (though a short public reply under one of their posts is often more likely to be seen). "
                f"If you'd rather send by email, say **\"mail him\"** and I'll check real published addresses first."
            )
        else:
            route_guidance = (
                f"**On sending it:** No verified email is on file for {person_name}. "
                f"{f'Reach them via **{target_channel.title()}** ({profile_url}). ' if profile_url else ''}"
                f"Reply with an email address anytime or say **\"mail him\"** to check published email doors."
            )

        reply = (
            f"Here's the message for **{person_name}**, ready to paste:\n\n"
            f"> {body_txt}\n\n"
            f"{route_guidance}"
        )
        actions = [{"label": "Copy Message", "action": "copy_message"}]
        if profile_url:
            actions.append({"label": f"Open {target_channel.upper()}", "action": f"open_url:{profile_url}"})
        actions.append({"label": "Check Email Routes", "action": "check_email_routes"})

        return reply, "jarvis", {
            "omnichannel": omni_dict,
            "copy_text": body_txt,
            "suggested_actions": actions,
        }

    async def _handle_outreach_email(self, user_id: str, message: str, context: str, conversation_id: str = None) -> tuple:
        """Handle outreach — tries Instinctive Conversational Outreach first, then bulk/pipeline."""
        conv_res = await self._handle_conversational_outreach(user_id, message, context, conversation_id)
        if conv_res is not None:
            return conv_res

        use_deep = os.environ.get("USE_DEEPAGENTS_OUTREACH", "").lower() == "true"
        
        if use_deep:
            return await self._handle_outreach_email_deep(user_id, message, context, conversation_id)
        
        # ===== LEGACY PATH (original implementation) =====
        try:
            from app.agents.outreach_graph import run_outreach_pipeline
            from app.services.email_outreach_service import EpisodicMemory, ApprovalQueue
            import asyncio


            
            # Truncate conversation history tightly specifically for extraction to save Groq TPM limits
            tight_context = context[-3000:] if len(context) > 3000 else context
            
            extract_prompt = f"""
You are an expert data extractor. The user wants to start an email outreach campaign.
Extract the prospect details from the conversation history and user request.
If the user refers to multiple people (e.g., "them", "all of them", "these founders"), 
look closely at the CONVERSATION HISTORY to find the list of people they are referring to.

Strictly output a JSON array of objects with these keys: 
"company_name" (string), "person_name" (string), "role" (string), "campaign_goal" (string), "recipient_email" (string or null)

CONVERSATION HISTORY:
{tight_context}

USER REQUEST: "{message}"
"""
            raw = await self._call_ai(extract_prompt)
            
            # Short-circuit if the API failed (e.g., rate limits)
            if "trouble connecting" in raw:
                return " **API Limit Reached:** My AI brain is currently rate-limited (too many requests at once). Please wait a few moments and try again.", "email_outreach_agent", {"error": "Rate limited"}

            import json as _json
            import re
            
            try:
                # Robust JSON array extraction using regex
                match = re.search(r'\[.*\]', raw, re.DOTALL)
                if match:
                    cleaned = match.group(0)
                    extracted_list = _json.loads(cleaned)
                else:
                    # Fallback to single object extraction if it forgot the array
                    match_obj = re.search(r'\{.*\}', raw, re.DOTALL)
                    if match_obj:
                        extracted_list = [_json.loads(match_obj.group(0))]
                    else:
                        raise ValueError("No JSON found")
                        
                if not isinstance(extracted_list, list):
                    extracted_list = [extracted_list]
                    
            except Exception as e:
                logger.error(f"Failed to parse extraction AI output: {e}\nRaw: {raw}")
                extracted_list = [{
                    "company_name": "Unknown",
                    "person_name": "the prospect",
                    "role": "Decision Maker",
                    "recipient_email": None,
                    "campaign_goal": message
                }]
            
            episodic_memory = EpisodicMemory.get_lessons(user_id)
            
            # Helper to process a single prospect
            async def process_single_prospect(prospect):
                # Only null out hallucinated emails — keep syntactically valid ones from CRM/context
                extracted_email = prospect.get("recipient_email")
                if extracted_email:
                    import re as _re
                    _email_pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
                    if not _re.match(_email_pattern, str(extracted_email).strip()):
                        extracted_email = None  # Discard malformed/hallucinated emails only

                from app.core.jarvis_kernel import JarvisKernel
                from app.core.task_context import Capability
                
                kernel = JarvisKernel()
                
                prospect_research = {
                    "name": prospect.get("person_name", "the prospect"),
                    "company": prospect.get("company_name", "Unknown"),
                    "role": prospect.get("role", "Decision Maker"),
                    "notes": f"CONVERSATION HISTORY:\n{context}\n\nUSER DIRECTIVE:\n{message}"
                }
                
                plan_dict = await kernel.execute(
                    user_id=user_id,
                    user_input=f"Write outreach to {prospect_research['name']} at {prospect_research['company']}",
                    capability_hint=Capability.OUTREACH,
                    inputs={
                        "prospect_research": prospect_research,
                        "goal": prospect.get("campaign_goal", message),
                        "tone": "professional"
                    }
                )
                
                primary_msg = plan_dict.get("primary_message", "")
                subject = "Hello"
                body = primary_msg
                if "Subject:" in primary_msg:
                    parts = primary_msg.split("\n\n", 1)
                    subject = parts[0].replace("Subject:", "").strip()
                    if len(parts) > 1:
                        body = parts[1].strip()
                        
                result = {
                    "trace_id": "kernel-trace-id",
                    "prospect_research": prospect_research,
                    "email_draft": {
                        "subject": subject,
                        "body": body,
                        "cta": ""
                    },
                    "critique": plan_dict.get("critique_json", {}),
                    "validation": {"verdict": "pass", "violations": []},
                    "reflexion_count": 1,
                    "final_verdict": "pass",
                    "recipient_email": extracted_email
                }
                
                queue_result = ApprovalQueue.add_draft(
                    user_id=user_id,
                    draft_data=result,
                    campaign_id=None,
                    prospect_id=None
                )
                return queue_result.get("draft_id", "N/A")

            # Run pipelines concurrently with a strict limit to avoid 429 Rate Limits
            # Reduced to 1 to strictly enforce sequential processing for Free-Tier APIs
            concurrency_limit = asyncio.Semaphore(1)

            async def sem_process(p):
                async with concurrency_limit:
                    # Stagger pipeline starts to bleed off burst limits
                    await asyncio.sleep(2)
                    return await process_single_prospect(p)

            draft_ids = await asyncio.gather(*(sem_process(p) for p in extracted_list))
            
            # Build bulk response and save pending actions
            response_parts = []
            saved_drafts = []
            
            from app.db.database import get_db_connection
            import json as _json
            conn = get_db_connection()
            
            for i, draft_id in enumerate(draft_ids):
                if draft_id == "N/A":
                    continue
                    
                prospect = extracted_list[i]
                extracted_email = prospect.get("recipient_email")
                
                # Update email if found
                if extracted_email:
                    ApprovalQueue.update_recipient_email(draft_id, extracted_email)
                
                # Fetch generated draft from DB to display
                draft_data = ApprovalQueue.get_draft_by_id(draft_id)
                if not draft_data:
                    continue
                    
                saved_drafts.append(draft_data)
                
                # ========== SAVE AS PENDING ACTION ==========
                if conversation_id:
                    self._pending_actions[f"{conversation_id}_{i}"] = {
                        "action": "send_email",
                        "draft_id": draft_id,
                        "recipient_email": extracted_email or draft_data.get("recipient_email"),
                        "subject": draft_data.get("subject", "No Subject"),
                        "user_id": user_id,
                        "created_at": datetime.now().isoformat()
                    }
                
                verdict = draft_data.get("critic_verdict", "unknown")
                verdict_emoji = "\u2705" if verdict == "pass" else "\u26a0\ufe0f" if verdict == "escalated" else "\ud83d\udd04"
                
                # Show full email body — no truncation
                body = draft_data.get("body", "")
                
                email_to = extracted_email or draft_data.get("recipient_email") or "*(no email on file)*"
                
                part = f"""\u2709\ufe0f **Draft for {prospect.get('person_name', 'Prospect')}** {verdict_emoji}
**To:** {email_to}
**Subject:** {draft_data.get('subject', 'N/A')}

{body}
"""
                response_parts.append(part)
            
            if not response_parts:
                return "I couldn't generate the drafts. Please try again.", "jarvis", {}
                
            header = f"\ud83d\udce8 **{len(response_parts)} Draft{'s' if len(response_parts) > 1 else ''} Ready**\n\n" if len(response_parts) > 1 else ""
            
            footer = "\n\n---\n\n\ud83d\ude80 **Say \"Send it\" to fire off immediately**, or \"Edit it\" to revise."
            
            response = header + "\n---\n".join(response_parts) + footer
            
            return response, "email_outreach_agent", {
                "prospects": extracted_list,
                "drafts_count": len(saved_drafts),
                "drafts_generated": len(saved_drafts),
                "drafts": saved_drafts,
                "suggested_actions": [
                    {"label": "Send them", "action": "send_emails"},
                    {"label": "Edit them", "action": "navigate_outreach"}
                ]
            }

        except Exception as e:
            logger.error(f"Outreach pipeline failed: {e}")
            return (
                f"I encountered an issue running the outreach pipeline: {str(e)[:100]}\n\n"
                f"You can also generate emails directly from the **Outreach** tab in the dashboard.",
                "jarvis", {"error": str(e)}
            )

    async def _handle_outreach_email_deep(self, user_id: str, message: str, context: str, conversation_id: str = None) -> tuple:
        """Handle outreach via DeepOutreachAgent (AI SDR v2 pipeline)."""
        try:
            from app.deepagents.outreach_agent import DeepOutreachAgent
            from app.services.email_outreach_service import EpisodicMemory, ApprovalQueue
            import asyncio

            sdr = DeepOutreachAgent()

            # ─── Step 1: Extract prospect details from the conversation ───
            tight_context = context[-3000:] if len(context) > 3000 else context

            extract_prompt = f"""
You are an expert data extractor. The user wants to start an email outreach campaign.
Extract the prospect details from the conversation history and user request.
If the user refers to multiple people (e.g., "them", "all of them", "these founders"), 
look closely at the CONVERSATION HISTORY to find the list of people they are referring to.

Strictly output a JSON array of objects with these keys: 
"company_name" (string), "person_name" (string), "role" (string), "campaign_goal" (string), "recipient_email" (string or null)

CONVERSATION HISTORY:
{tight_context}

USER REQUEST: "{message}"
"""
            raw = await self._call_ai(extract_prompt)

            if "trouble connecting" in raw:
                return " **API Limit Reached:** My AI brain is currently rate-limited. Please wait a moment and try again.", "email_outreach_agent", {"error": "Rate limited"}

            import json as _json

            try:
                match = re.search(r'\[.*\]', raw, re.DOTALL)
                if match:
                    extracted_list = _json.loads(match.group(0))
                else:
                    match_obj = re.search(r'\{.*\}', raw, re.DOTALL)
                    if match_obj:
                        extracted_list = [_json.loads(match_obj.group(0))]
                    else:
                        raise ValueError("No JSON found")
                if not isinstance(extracted_list, list):
                    extracted_list = [extracted_list]
            except Exception as e:
                logger.error(f"Failed to parse extraction AI output: {e}\nRaw: {raw}")
                extracted_list = [{
                    "company_name": "Unknown",
                    "person_name": "the prospect",
                    "role": "Decision Maker",
                    "recipient_email": None,
                    "campaign_goal": message,
                }]

            episodic_memory = EpisodicMemory.get_lessons(user_id)

            # ─── Step 2: Run the AI SDR pipeline + Omnichannel Discovery for each prospect ───
            from app.intelligence.contact_discovery import ContactDiscoveryEngine

            async def process_prospect(prospect):
                extracted_email = prospect.get("recipient_email")
                if extracted_email:
                    import re as _re
                    _email_pat = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
                    if not _re.match(_email_pat, str(extracted_email).strip()):
                        extracted_email = None  # Discard malformed emails only

                comp_name = prospect.get("company_name", "")
                pers_name = prospect.get("person_name", "the prospect")

                omni = await ContactDiscoveryEngine.discover_omnichannel(
                    person_name=pers_name,
                    company_name=comp_name if comp_name != "Unknown" else "",
                    role=prospect.get("role", "Decision Maker"),
                    explicit_email=extracted_email or "",
                )
                if omni.is_usable and omni.discovered_email:
                    extracted_email = omni.discovered_email
                    prospect["recipient_email"] = extracted_email

                result = await sdr.run(
                    user_id=user_id,
                    company_name=comp_name or omni.target_company or "Unknown",
                    person_name=pers_name,
                    role=prospect.get("role", "Decision Maker"),
                    campaign_goal=prospect.get("campaign_goal", message),
                    tone="professional",
                    additional_context=f"CONVERSATION HISTORY:\n{context}\n\nUSER DIRECTIVE:\n{message}",
                    episodic_memory=episodic_memory,
                    recipient_email=extracted_email or "",
                )

                result["recipient_email"] = extracted_email
                result["omnichannel"] = omni.model_dump()

                queue_result = ApprovalQueue.add_draft(
                    user_id=user_id,
                    draft_data=result,
                    campaign_id=None,
                    prospect_id=None,
                )
                return queue_result.get("draft_id", "N/A"), result

            # Sequential processing to avoid rate limits
            pipeline_results = []
            for p in extracted_list:
                draft_id, result = await process_prospect(p)
                pipeline_results.append((draft_id, result))
                if len(extracted_list) > 1:
                    await asyncio.sleep(2)

            # ─── Step 3: Build Strategic SDR Plan response ───
            response_parts = []
            saved_drafts = []

            for i, (draft_id, result) in enumerate(pipeline_results):
                if draft_id == "N/A":
                    continue

                prospect = extracted_list[i]
                extracted_email = prospect.get("recipient_email")

                if extracted_email:
                    ApprovalQueue.update_recipient_email(draft_id, extracted_email)

                draft_data = ApprovalQueue.get_draft_by_id(draft_id)
                if not draft_data:
                    continue

                saved_drafts.append(draft_data)

                # Save pending action
                if conversation_id:
                    self._pending_actions[f"{conversation_id}_{i}"] = {
                        "action": "send_email",
                        "draft_id": draft_id,
                        "recipient_email": extracted_email or draft_data.get("recipient_email"),
                        "subject": draft_data.get("subject", "No Subject"),
                        "user_id": user_id,
                        "created_at": datetime.now().isoformat(),
                    }

                # Format using the SDR plan formatter + honest omnichannel status
                part = sdr.format_sdr_plan(result, prospect.get("person_name", "Prospect"))
                omni = result.get("omnichannel", {})
                if not (extracted_email or draft_data.get("recipient_email")):
                    rec_ch = omni.get("recommended_channel", "none")
                    ch_url = omni.get("channels", {}).get(rec_ch, {}).get("value", "") if rec_ch != "none" else ""
                    if rec_ch != "none" and ch_url:
                        part = (
                            f"⚠️ **No verified email found for {prospect.get('person_name', 'this prospect')}.**\n"
                            f"Do you have their email address? Reply with it to send automatically.\n\n"
                            f"If not, I found their verified **{rec_ch.upper()}** ({ch_url}). "
                            f"Here is a tailored **{rec_ch.title()}** message ready to send:\n\n"
                            f"> {draft_data.get('body', '').strip()}"
                        )
                    else:
                        part = (
                            f"⚠️ **No verified email or social profile found for {prospect.get('person_name', 'this prospect')}.**\n"
                            f"Reply with their email address or profile link and I will prepare and send the outreach."
                        )
                response_parts.append(part)

            if not response_parts:
                return "I couldn't generate the drafts. Please try again.", "jarvis", {}

            has_any_email = any(bool(d.get("recipient_email")) for d in saved_drafts)
            header = (
                f"🎯 **AI SDR: {len(response_parts)} Campaign{'s' if len(response_parts) > 1 else ''} Ready**\n\n"
                if len(response_parts) > 1
                else ""
            )
            footer = (
                "\n\n---\n\n🚀 **Say \"Send it\" to fire off immediately**, or \"Edit it\" to revise."
                if has_any_email
                else "\n\n---\n\n💬 **Reply with their email address**, or say **\"Use LinkedIn\" / \"Use X\"** to switch channels."
            )

            response = header + "\n---\n".join(response_parts) + footer

            return response, "email_outreach_agent", {
                "prospects": extracted_list,
                "drafts_count": len(saved_drafts),
                "drafts_generated": len(saved_drafts),
                "drafts": saved_drafts,
                "suggested_actions": [
                    {"label": "Send them", "action": "send_emails"},
                    {"label": "Edit them", "action": "navigate_outreach"},
                ],
            }

        except Exception as e:
            logger.error(f"DeepOutreach pipeline failed: {e}")
            
            # User-friendly error message
            friendly_msg = (
                "🔍 **AI SDR Brain is currently overloaded.**\n\n"
                "I encountered a temporary issue with my specialist agents (likely a rate limit or connection hiccup). "
                "I've logged the error for my engineers to review.\n\n"
                "**What you can do:**\n"
                "• Try again in a few moments.\n"
                "• Manually generate outreach from the **Outreach** tab.\n"
                "• Check your internet connection."
            )
            
            return (
                friendly_msg,
                "jarvis",
                {"error": str(e)},
            )

    
    async def _handle_future_agent(self, intent: JarvisIntent, message: str, context: str) -> tuple:
        # Handle intents for agents that are not built yet
        agent_names = {
            JarvisIntent.FINANCIAL_QUERY: ("CFO Agent", ""),
        }
        agent_name, emoji = agent_names.get(intent, ("Specialist", ""))
        
        prompt = (
            f"You are Jarvis, the AI Chief of Staff for FounderOS.\n"
            f"The user asked about something that would normally go to the {agent_name} agent,\n"
            f"but that agent is not built yet. Answer the question yourself with your best knowledge.\n\n"
            f"{context}\n\n"
            f"USER'S QUESTION: {message}\n\n"
            f"Answer helpfully and practically. At the end, mention that a dedicated {agent_name} agent "
            f"is coming soon for even better {agent_name.lower()} capabilities.\n"
        )
        response = await self._call_ai(prompt)
        response += f"\n\n> {emoji} *The dedicated **{agent_name}** agent is coming soon for even deeper capabilities!*"
        return response, "jarvis", {"intended_agent": agent_name}
    
    async def _handle_proactive_brief(self, user_id: str, message: str) -> tuple:
        """
        Handle 'Brief me' / 'What's new?' requests.
        Generates a real-time intelligence brief from all data sources.
        """
        try:
            from app.services.proactive_engine import ProactiveEngine, format_brief_for_chat
            
            # Try to generate a fresh brief
            brief = await ProactiveEngine.generate_daily_brief(user_id)
            formatted = format_brief_for_chat(brief)

            return formatted, "proactive_engine", {
                "signal_count": brief.get("signal_count", 0),
                "breakdown": brief.get("breakdown", {})
            }
        except Exception as e:
            logger.error(f"Proactive brief error: {e}")
            # Fallback: try to get the last saved brief
            try:
                from app.services.proactive_engine import ProactiveEngine, format_brief_for_chat
                saved = ProactiveEngine.get_latest_brief(user_id)
                if saved:
                    formatted = format_brief_for_chat(saved.get("brief", {}))
                    return formatted, "proactive_engine", {"cached": True}
            except:
                pass

            return (
                "I couldn't generate your brief right now. This usually means there's no CRM "
                "or outreach data yet. Start by finding some leads and sending outreach — "
                "then I'll have signals to brief you on! 🧠",
                "jarvis",
                {"error": str(e)}
            )
    
    async def _handle_usage_stats(self, user_id: str) -> tuple:
        """Handle 'show me costs' / 'token usage' requests."""
        parts = []
        
        # 1. Model usage (from CostTracker)
        try:
            from app.services.model_router import format_cost_for_chat
            cost_report = format_cost_for_chat(user_id)
            parts.append(cost_report)
        except Exception as e:
            parts.append(f"*Cost tracking data unavailable: {e}*")
        
        # 2. Cache savings
        try:
            from app.services.search_cache import cache_stats
            stats = cache_stats()
            parts.append("\n## 🗄️ Search Cache Performance")
            parts.append(f"**Cached Entries**: {stats.get('total_entries', 0)}")
            parts.append(f"**Cache Hits**: {stats.get('total_hits', 0)}")
            parts.append(f"**Estimated Savings**: {stats.get('estimated_savings', '$0.00')}")
            
            by_source = stats.get("by_source", {})
            if by_source:
                parts.append("\n### By Source")
                for src, data in by_source.items():
                    parts.append(f"  • **{src}**: {data['entries']} entries, {data['hits']} hits")
        except Exception as e:
            parts.append(f"\n*Cache stats unavailable: {e}*")
        
        response = "\n".join(parts)
        if not response.strip():
            response = "No usage data tracked yet. Start using the platform and I'll track costs automatically! 💰"
        
        return response, "model_router", {"type": "usage_stats"}
    
    async def _handle_market_research(self, user_id: str, message: str, details: dict, context: str, conversation_id: str = None, status_callback=None) -> tuple:
        """Handle market research & startup landscape discovery with live web intelligence."""
        try:
            msg_lower = message.lower()
            is_landscape = any(
                w in msg_lower for w in [
                    "top", "startups", "companies", "landscape", "funding", "raised", 
                    "competitors", "competitor", "market", "industry", "ecosystem", "trends", "list", 
                    "best", "seed", "series", "venture", "who raised", "which", "identify", "find"
                ]
            )

            # Case A: Market Landscape / Startup Discovery / Multi-Entity Research
            if is_landscape:
                if status_callback:
                    await status_callback("Analyzing research objective & market scope...")

                from app.deepagents.sales_agent import _tavily_search
                import asyncio
                import json
                import re

                # 1. Formulate 2-3 laser-targeted queries with modern temporal awareness
                year_context = datetime.now().year
                queries = [
                    f"{message} {year_context}",
                    f"{message} funding round investors",
                    f"site:inc42.com OR site:yourstory.com OR site:techcrunch.com OR site:entrackr.com {message}"
                ]

                if status_callback:
                    await status_callback(f"Searching venture databases & real-time sources ({len(queries)} queries)...")

                search_tasks = [asyncio.to_thread(_tavily_search, q, 6) for q in queries]
                search_results = await asyncio.gather(*search_tasks, return_exceptions=True)

                flattened_results = []
                unique_urls = set()
                for r in search_results:
                    if isinstance(r, list):
                        for item in r:
                            url = item.get("url")
                            if url and url not in unique_urls:
                                unique_urls.add(url)
                                flattened_results.append(item)

                if status_callback:
                    await status_callback("Synthesizing market intelligence & verified funding data...")

                # Build search context
                search_context_blocks = []
                for res in flattened_results[:15]:
                    search_context_blocks.append(
                        f"Title: {res.get('title')}\nURL: {res.get('url')}\nContent: {res.get('snippet')}"
                    )
                search_context_str = "\n\n---\n\n".join(search_context_blocks)

                synthesis_prompt = f"""You are Jarvis, an elite Startup Intelligence and Co-Founder AI.
The founder asked: "{message}"

LIVE WEB SEARCH RESULTS:
{search_context_str if search_context_str.strip() else "Note: No live search results returned. Use your extensive, verified knowledge base."}

INSTRUCTIONS:
Provide an authoritative, executive-grade Market Intelligence Briefing that directly answers the founder's prompt.
Strictly adhere to the user's criteria (e.g. if they asked for Indian AI startups, focus exclusively on Indian AI startups, NOT giant multinational tech conglomerates like Google, Microsoft, Adobe, or IBM).

OUTPUT FORMAT:
1. **Executive Overview**: A crisp 2-3 sentence strategic summary of the market activity, funding climate, and key trends.
2. **Comparative Intelligence Table**:
| # | Startup | HQ / Location | Founders / Leadership | Recent Funding & Stage | Lead Investors | Core AI Focus / Product |
|---|---------|---------------|----------------------|------------------------|----------------|-------------------------|
(Include up to 5 qualifying companies with exact factual details)
3. **Deep Startup Profiles** (For each qualifying company):
### [Number]. [Company Name] ([Founding Year / HQ])
- **Founders & Leadership**: Names and background
- **Recent Funding Details**: Exact amount (e.g., $41M Series A, $12M Seed), date/period, and key venture backers
- **Core AI Technology & Product**: What problem they solve and their technological differentiation
- **Market Traction & Moat**: Key milestones, customers, or why they are winning
- **Verified Sources**: Markdown links in format [Source Title](URL) using the URLs from the search results above
4. **Strategic Takeaways**: 2-3 sharp takeaways for a founder/investor.
5. **Interactive Co-Founder Next Steps**:
Give 3 bullet points showing how FounderOS-AI can help them take action:
- 🎯 **"Say 'Find founder leads for these startups'** to extract verified emails & LinkedIn profiles for outreach."
- ✉️ **"Say 'Draft an outreach email to [Company]'** to initiate a partnership or pitch."
- 📊 **"Say 'Deep dive into [Company]'** for a full competitive tear-down."

Tone: Sophisticated, crisp, evidence-backed, flagship co-founder. No fluff, no hallucinated numbers."""

                response = await self._call_ai(synthesis_prompt)

                # Track discovered research for seamless follow-up
                if conversation_id:
                    self._pending_actions[f"{conversation_id}_market_research"] = {
                        "action": "market_research_handoff",
                        "query": message,
                        "user_id": user_id,
                        "created_at": str(datetime.now())
                    }

                return response, "research_agent", {"market_query": message, "sources_count": len(flattened_results)}

            # Case B: Single Entity / Prospect Research (Legacy & Deep)
            if status_callback:
                await status_callback("Extracting target company and person...")
            
            extract_prompt = f"""
            Extract the target company, person name, and role from the user's research request.
            If missing, use sensible defaults ("Unknown", "Unknown", "Unknown").
            Request: "{message}"
            Return ONLY a valid JSON object with keys: "company_name", "person_name", "role", "additional_context"
            """
            raw_json = await self._call_ai(extract_prompt)
            import json
            import re
            
            try:
                match = re.search(r'\{.*\}', raw_json, re.DOTALL)
                parsed = json.loads(match.group(0)) if match else json.loads(raw_json)
            except Exception:
                parsed = {"company_name": message, "person_name": "Unknown", "role": "Unknown", "additional_context": ""}
            
            from app.config import USE_DEEPAGENTS_RESEARCH
            if USE_DEEPAGENTS_RESEARCH:
                if status_callback: await status_callback("DeepResearchAgent is analyzing data...")
                from app.deepagents.research_agent import deep_research_agent
                result = await deep_research_agent.research(
                    company_name=parsed.get("company_name", "Unknown"),
                    person_name=parsed.get("person_name", "Unknown"),
                    role=parsed.get("role", "Unknown"),
                    additional_context=parsed.get("additional_context", ""),
                    user_id=user_id
                )
            else:
                if status_callback: await status_callback("ResearchAgent is analyzing data...")
                from app.agents.research_agent import ResearchAgent
                agent = ResearchAgent()
                result = await agent.research(
                    company_name=parsed.get("company_name", "Unknown"),
                    person_name=parsed.get("person_name", "Unknown"),
                    role=parsed.get("role", "Unknown"),
                    additional_context=parsed.get("additional_context", ""),
                    user_id=user_id
                )
            
            res = result.dict() if hasattr(result, "dict") else result.model_dump()
            
            response = f"**Research Complete: {res.get('company_name')}**\n\n"
            response += f"**Summary:** {res.get('company_summary')}\n"
            response += f"**Industry:** {res.get('industry')} | **Size:** {res.get('company_size')}\n\n"
            
            if res.get('prospect_name') and res.get('prospect_name') != "Unknown":
                response += f"**Key Contact:** {res.get('prospect_name')} ({res.get('prospect_role')})\n"
                if res.get('prospect_context'):
                    response += f"**Context:** {res.get('prospect_context')}\n\n"
            
            if res.get('pain_points'):
                response += "**Potential Pain Points:**\n" + "\n".join([f"- {p}" for p in res.get('pain_points')]) + "\n\n"
                
            if res.get('talking_points'):
                response += "**Talking Points for Outreach:**\n" + "\n".join([f"- {t}" for t in res.get('talking_points')]) + "\n"
                
            return response, "research_agent", {"research_data": res}
            
        except Exception as e:
            logger.error(f"Market Research failed: {e}", exc_info=True)
            return f"I encountered an error running the market research: {str(e)[:150]}", "jarvis", {"error": str(e)}
    
    # =========================================================================
    # ACTION EXECUTION  ACTUALLY DO THINGS
    # =========================================================================
    
    async def _handle_execute_action(
        self, user_id: str, message: str, details: dict, conversation_id: str
    ) -> tuple:
        """
        ACTUALLY execute an action  post to LinkedIn, schedule, etc.
        This is what makes Jarvis different from a chatbot.
        """
        # Find ONLY executable pending actions associated with this conversation ID
        EXECUTABLE_ACTIONS = {"send_email", "publish", "trigger_lead_handoff"}
        pending_keys = [
            k for k in self._pending_actions.keys()
            if (k == conversation_id or str(k).startswith(f"{conversation_id}_"))
            and not str(k).endswith(("_outreach_context", "_market_research", "_leadgen"))
            and self._pending_actions.get(k, {}).get("action") in EXECUTABLE_ACTIONS
        ]
        
        if not pending_keys:
            # No pending action  tell user to generate something first
            return (
                "I don't have any content ready to post or send yet. Tell me what you'd like to create!\n\n"
                "For example:\n"
                "- \"Write a LinkedIn post about AI trends\"\n"
                "- \"Outreach to someone@company.com about our new tool\"\n\n"
                "Once I generate the content, just say **\"Post it\"** or **\"Send it\"** and I'll execute!",
                "jarvis", {}
            )
        
        import asyncio
        from app.services.email_outreach_service import ApprovalQueue, EpisodicMemory
        from app.services.email_sender import send_email
        
        results = []
        is_email_bulk = False
        
        for p_key in list(pending_keys):
            pending = self._pending_actions.get(p_key)
            if not pending: continue
            
            action_type = pending.get("action")
            
            # ===== EXECUTE EMAIL SEND =====
            if action_type == "send_email":
                is_email_bulk = True
                draft_id = pending.get("draft_id")
                recipient_email = pending.get("recipient_email")
                
                if not recipient_email:
                    results.append("❌ Missing email address for one of the drafts. Reply with the email address to send.")
                    continue
                    
                draft = ApprovalQueue.get_draft_by_id(draft_id) if draft_id else None
                email_subject = (draft.get("subject") if draft else None) or pending.get("subject") or "Quick note"
                email_body = (draft.get("body") if draft else None) or pending.get("body") or ""
                if not email_body:
                    results.append("❌ Lost track of the draft body. Try regenerating.")
                    continue
                    
                logger.info(f" Jarvis executing email send to {recipient_email}")
                
                # ATXP: Create a transaction for this email send
                txn = create_email_transaction(
                    user_id=user_id,
                    agent=AgentRole.EXECUTOR.value,
                    to_email=recipient_email,
                    subject=email_subject,
                    body=email_body,
                    draft_id=draft_id or ""
                )
                
                result = await asyncio.to_thread(
                    send_email,
                    user_id=user_id,
                    to_email=recipient_email,
                    subject=email_subject,
                    body=email_body,
                    correlation_id=txn.id,
                    atxp_txn_id=txn.id,
                )
                
                if result.get("success"):
                    if draft_id:
                        ApprovalQueue.mark_sent(draft_id, result["message_id"], recipient_email)
                        EpisodicMemory.log_sent_event(user_id, draft_id, recipient_email, email_subject)
                    
                    from app.services.email_outreach_service import Mem0
                    import datetime
                    wake_time = (datetime.datetime.utcnow() + datetime.timedelta(days=3)).isoformat()
                    Mem0.update_relationship_state(
                        user_id=user_id,
                        prospect_email=recipient_email,
                        state=f"Email sent '{email_subject}'. Awaiting reply.",
                        next_action="Bump Email",
                        wake_at=wake_time
                    )
                    
                    del self._pending_actions[p_key]
                    results.append(f"✅ Sent email to `{recipient_email}` (Subject: *{email_subject}*)")
                    ATXPLedger.execute(txn.id, result={"message_id": result["message_id"]})
                    try:
                        from app.services.proof_to_pay import ProofToPayEngine
                        ProofToPayEngine.record_execution(
                            user_id=user_id,
                            agent_name="EmailOutreachAgent",
                            action_type="email_send",
                            task_description=f"Send email to {recipient_email}: {email_subject}",
                            success=True,
                            authorized=True,
                            evidence_reference=str(result["message_id"]),
                            idempotency_key=f"p2p_email_{txn.id}",
                            correlation_id=txn.id,
                            metadata={"recipient": recipient_email},
                        )
                    except Exception as p2p_err:
                        logger.warning(f"Proof-to-Pay email billing skipped: {p2p_err}")
                else:
                    err_txt = result.get("error") or "Unknown email delivery failure"
                    results.append(f"❌ Failed to send to `{recipient_email}`: {err_txt}")
                    ATXPLedger.execute(txn.id, error=err_txt)
                    try:
                        from app.services.proof_to_pay import ProofToPayEngine
                        ProofToPayEngine.record_execution(
                            user_id=user_id,
                            agent_name="EmailOutreachAgent",
                            action_type="email_send",
                            task_description=f"Send email to {recipient_email}: {email_subject}",
                            success=False,
                            authorized=True,
                            evidence_reference="",
                            idempotency_key=f"p2p_email_{txn.id}",
                            correlation_id=txn.id,
                            error_reason=err_txt,
                        )
                    except Exception as p2p_err:
                        logger.warning(f"Proof-to-Pay failed email log skipped: {p2p_err}")

            # ===== EXECUTE LEAD GEN HANDOFF =====
            elif action_type == "trigger_lead_handoff":
                prospect_ids = pending.get("prospect_ids", "")
                if not prospect_ids:
                    return "I don't have any prospects saved to draft emails for.", "jarvis", {}
                
                try:
                    del self._pending_actions[p_key]
                    # Delegate directly to the V2 Deep AI SDR Engine for flagship strategic plans
                    return await self._handle_outreach_email_deep(
                        user_id=user_id,
                        message=f"Draft personalized outreach campaigns for these discovered prospects.",
                        context=legacy_context,
                        conversation_id=conversation_id
                    )
                except Exception as e:
                    logger.error(f"Lead handoff failed: {e}")
                    return f" Failed to trigger email outreach: {e}", "jarvis", {"error": str(e)}
            
            # ===== NORMAL POST PUBLISHING =====
            else:
                content = pending.get("content", "")
                platform = details.get("target_platform") or pending.get("platform", "linkedin")
                
                logger.info(f" Jarvis executing: publish to {platform}")
                
                if platform == "linkedin":
                    # ATXP: Create a LinkedIn post transaction
                    txn = create_linkedin_transaction(user_id, content)
                    return await self._execute_linkedin_post(user_id, content, conversation_id, txn)
                elif platform == "discord":
                    return await self._execute_discord_post(user_id, content, conversation_id)
                else:
                    try:
                        from app.db.database import get_db_connection
                        import uuid
                        post_id = str(uuid.uuid4())
                        conn = get_db_connection()
                        conn.execute("""
                            INSERT INTO posts (id, user_id, content, platform, status)
                            VALUES (?, ?, ?, ?, 'draft')
                        """, (post_id, user_id, content, platform))
                        conn.commit()
                        conn.close()
                        
                        del self._pending_actions[p_key]
                        return f" **Saved to your {platform.capitalize()} queue!**\n\nThe API integration for {platform.capitalize()} is still under construction, but I've saved the content so you don't lose it.", "jarvis", {"post_id": post_id}
                    except Exception as e:
                        return f" Failed to save post: {e}", "jarvis", {"error": str(e)}

        if is_email_bulk:
            header = f" **Executed {len(results)} email{'s' if len(results) > 1 else ''}!**\n\n"
            body = "\n".join(results)
            return header + body, "jarvis", {"action": "email_sent_bulk"}
    
    async def _execute_linkedin_post(self, user_id: str, content: str, conversation_id: str, txn: ATXPTransaction = None) -> tuple:
        """Post to LinkedIn using connected OAuth account first, with cookie HTTP fallback only if configured."""
        try:
            from app.db.database import get_db_connection
            from app.services.content_publisher import LinkedInPublisher
            from app.services.linkedin_oauth import linkedin_oauth

            # 1. Check connected OAuth account in DB
            conn = get_db_connection()
            row = conn.execute(
                """
                SELECT id, access_token, refresh_token, page_id, account_name, expires_at
                FROM connected_accounts
                WHERE user_id = ? AND platform = 'linkedin' AND is_active = 1
                ORDER BY updated_at DESC LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            conn.close()

            oauth_error = None
            if row and row["access_token"]:
                access_token = row["access_token"]
                refresh_token = row["refresh_token"]
                author_urn = row["page_id"] or ""

                # Refresh if expired
                if row["expires_at"] and refresh_token:
                    try:
                        exp_dt = datetime.fromisoformat(str(row["expires_at"]).replace("Z", ""))
                        if datetime.now() >= exp_dt:
                            ok_ref, ref_data = await linkedin_oauth.refresh_access_token(refresh_token)
                            if ok_ref and ref_data.get("access_token"):
                                access_token = ref_data["access_token"]
                                conn2 = get_db_connection()
                                conn2.execute(
                                    "UPDATE connected_accounts SET access_token = ?, expires_at = ?, updated_at = datetime('now') WHERE id = ?",
                                    (access_token, ref_data.get("expires_at"), row["id"]),
                                )
                                conn2.commit()
                                conn2.close()
                    except Exception as ref_err:
                        logger.warning(f"LinkedIn token expiry check/refresh skipped: {ref_err}")

                # Fetch author_urn if missing
                if not author_urn:
                    ok_prof, prof = await linkedin_oauth.get_user_profile(access_token)
                    if ok_prof and prof.get("sub"):
                        author_urn = f"urn:li:person:{prof['sub']}"

                if author_urn:
                    publisher = LinkedInPublisher()
                    post_res = await publisher.post_text(
                        access_token=access_token,
                        author_urn=author_urn,
                        content=content,
                    )
                    if post_res.error and "401" in str(post_res.error):
                        # Attempt automatic refresh if refresh_token exists, else mark stale token inactive
                        if refresh_token:
                            ok_ref, ref_data = await linkedin_oauth.refresh_access_token(refresh_token)
                            if ok_ref and ref_data.get("access_token"):
                                access_token = ref_data["access_token"]
                                conn_r = get_db_connection()
                                conn_r.execute(
                                    "UPDATE connected_accounts SET access_token = ?, expires_at = ?, updated_at = datetime('now') WHERE id = ?",
                                    (access_token, ref_data.get("expires_at"), row["id"]),
                                )
                                conn_r.commit()
                                conn_r.close()
                                post_res = await publisher.post_text(
                                    access_token=access_token,
                                    author_urn=author_urn,
                                    content=content,
                                )
                        if not post_res.success and "401" in str(post_res.error or ""):
                            try:
                                conn_deact = get_db_connection()
                                conn_deact.execute("UPDATE connected_accounts SET is_active = 0 WHERE id = ?", (row["id"],))
                                conn_deact.commit()
                                conn_deact.close()
                            except Exception:
                                pass

                    if post_res.success:
                        post_id = post_res.post_id or str(uuid.uuid4())
                        try:
                            conn3 = get_db_connection()
                            conn3.execute(
                                """
                                INSERT INTO posts (id, user_id, content, platform, status, created_at, metadata)
                                VALUES (?, ?, ?, 'linkedin', 'published', ?, ?)
                                """,
                                (post_id, user_id, content, datetime.now(), json.dumps({"method": "oauth_api", "url": post_res.url})),
                            )
                            conn3.commit()
                            conn3.close()
                        except Exception as db_err:
                            logger.warning(f"Could not save post to DB: {db_err}")

                        if conversation_id in self._pending_actions:
                            del self._pending_actions[conversation_id]
                        if txn:
                            ATXPLedger.execute(txn.id, result={"post_id": post_id, "url": post_res.url})
                        try:
                            from app.services.proof_to_pay import ProofToPayEngine
                            ProofToPayEngine.record_execution(
                                user_id=user_id,
                                agent_name="LinkedInMarketingAgent",
                                action_type="linkedin_post",
                                task_description=f"Published LinkedIn post ({content[:60]}...)",
                                success=True,
                                authorized=True,
                                evidence_reference=str(post_res.url or post_id),
                                idempotency_key=f"p2p_li_{txn.id if txn else post_id}",
                                correlation_id=txn.id if txn else post_id,
                                metadata={"method": "oauth_api", "post_id": post_id},
                            )
                        except Exception as p2p_err:
                            logger.warning(f"Proof-to-Pay LinkedIn billing skipped: {p2p_err}")

                        feed_url = post_res.url or "https://www.linkedin.com/feed/"
                        return (
                            f"✅ **Posted to LinkedIn** as **{row['account_name'] or 'your connected account'}**!\n\n"
                            f"[View your post]({feed_url})\n\n"
                            f"Want me to repurpose this for X or another channel?",
                            "jarvis_executor",
                            {
                                "action": "published",
                                "platform": "linkedin",
                                "method": "oauth_api",
                                "post_url": feed_url,
                                "atxp_txn": txn.id if txn else None,
                            },
                        )
                    oauth_error = post_res.error
                else:
                    oauth_error = "Could not resolve LinkedIn author URN from connected profile."

            # 2. Fallback to cookie HTTP ONLY if LINKEDIN_LI_AT is explicitly configured in env
            if os.getenv("LINKEDIN_LI_AT"):
                from app.services.linkedin_http import post_to_linkedin
                success, msg = await post_to_linkedin(content)
                if success:
                    post_id = str(uuid.uuid4())
                    try:
                        conn4 = get_db_connection()
                        conn4.execute(
                            """
                            INSERT INTO posts (id, user_id, content, platform, status, created_at, metadata)
                            VALUES (?, ?, ?, 'linkedin', 'published', ?, ?)
                            """,
                            (post_id, user_id, content, datetime.now(), json.dumps({"method": "http_cookies"})),
                        )
                        conn4.commit()
                        conn4.close()
                    except Exception as db_err:
                        logger.warning(f"Could not save post to DB: {db_err}")

                    if conversation_id in self._pending_actions:
                        del self._pending_actions[conversation_id]
                    if txn:
                        ATXPLedger.execute(txn.id, result={"post_id": post_id})
                    try:
                        from app.services.proof_to_pay import ProofToPayEngine
                        ProofToPayEngine.record_execution(
                            user_id=user_id,
                            agent_name="LinkedInMarketingAgent",
                            action_type="linkedin_post",
                            task_description=f"Published LinkedIn post ({content[:60]}...)",
                            success=True,
                            authorized=True,
                            evidence_reference=str(post_id),
                            idempotency_key=f"p2p_li_{txn.id if txn else post_id}",
                            correlation_id=txn.id if txn else post_id,
                            metadata={"method": "http_cookies", "post_id": post_id},
                        )
                    except Exception as p2p_err:
                        logger.warning(f"Proof-to-Pay LinkedIn billing skipped: {p2p_err}")

                    return (
                        "✅ **Posted to LinkedIn successfully!**\n\n"
                        "[View your feed](https://www.linkedin.com/feed/)",
                        "jarvis_executor",
                        {
                            "action": "published",
                            "platform": "linkedin",
                            "method": "http_cookies",
                            "atxp_txn": txn.id if txn else None,
                        },
                    )
                err_msg = oauth_error or msg
            else:
                err_msg = oauth_error or "LinkedIn is not connected yet. Connect it in Settings -> Accounts."

            if txn:
                ATXPLedger.execute(txn.id, error=err_msg)
            try:
                from app.services.proof_to_pay import ProofToPayEngine
                ProofToPayEngine.record_execution(
                    user_id=user_id,
                    agent_name="LinkedInMarketingAgent",
                    action_type="linkedin_post",
                    task_description=f"Attempted LinkedIn post ({content[:60]}...)",
                    success=False,
                    authorized=True,
                    evidence_reference="",
                    idempotency_key=f"p2p_li_{txn.id if txn else uuid.uuid4().hex[:8]}",
                    correlation_id=txn.id if txn else "",
                    error_reason=err_msg,
                )
            except Exception as p2p_err:
                logger.warning(f"Proof-to-Pay LinkedIn failure log skipped: {p2p_err}")
            return (
                f"LinkedIn posting issue: {err_msg}\n\n"
                f"Your post is saved — click **Reconnect LinkedIn** below (or reconnect in **Settings → Accounts**) and then say **'Post it'** to publish.",
                "jarvis",
                {
                    "action": "publish_failed",
                    "error": err_msg,
                    "copy_text": content,
                    "suggested_actions": [
                        {"label": "Reconnect LinkedIn", "action": "reconnect_linkedin"},
                        {"label": "Retry Post", "action": "post_it"},
                        {"label": "Copy Post", "action": "copy_message"},
                    ],
                },
            )

        except Exception as e:
            logger.error(f"LinkedIn execution error: {e}")
            return (
                f"Something went wrong posting to LinkedIn: {str(e)[:120]}\n\n"
                f"Your content is still saved. Say 'Post it' again to retry.",
                "jarvis", {"action": "error", "error": str(e)}
            )

    
    async def _execute_discord_post(self, user_id: str, content: str, conversation_id: str) -> tuple:
        """Actually post to Discord via webhook."""
        try:
            from app.db.database import get_db_connection
            from app.services.content_publisher import DiscordPublisher
            
            conn = get_db_connection()
            row = conn.execute("""
                SELECT webhook_url, account_name
                FROM connected_accounts
                WHERE user_id = ? AND platform = 'discord' AND is_active = 1
            """, (user_id,)).fetchone()
            conn.close()
            
            if not row or not row["webhook_url"]:
                return (
                    " **Discord is not connected yet.**\n\n"
                    "To post to Discord, add a webhook URL:\n"
                    "1. Go to **Dashboard  Connected Accounts**\n"
                    "2. Click **Connect Discord**\n"
                    "3. Paste your webhook URL\n\n"
                    "_Your content is still saved and ready._",
                    "jarvis", {"action": "discord_not_connected"}
                )
            
            publisher = DiscordPublisher()
            result = await publisher.post_to_webhook(
                webhook_url=row["webhook_url"],
                content=content
            )
            
            if result.success:
                if conversation_id in self._pending_actions:
                    del self._pending_actions[conversation_id]
                return (
                    f" **Posted to Discord** ({row['account_name'] or 'server'}) **successfully!**\n\n"
                    f"Want me to post to another platform or create new content?",
                    "jarvis_executor", {"action": "published", "platform": "discord"}
                )
            else:
                return (
                    f" Discord posting failed: {result.error}\n"
                    f"Check your webhook URL and try again.",
                    "jarvis", {"action": "publish_failed", "error": result.error}
                )
        except Exception as e:
            return f"Discord error: {str(e)[:100]}", "jarvis", {"error": str(e)}
    
    async def _handle_approval(self, user_id: str, message: str, conversation_id: str) -> tuple:
        """Handle rejection/cancellation of pending actions."""
        if conversation_id in self._pending_actions:
            del self._pending_actions[conversation_id]
            return (
                "Got it  content discarded. Want me to generate something new? ",
                "jarvis", {"action": "discarded"}
            )
        return (
            "Nothing pending to cancel. What would you like me to do? ",
            "jarvis", {}
        )
    
    # =========================================================================
    # AI CALLING  ANTHROPIC PRIMARY, GEMINI/GROQ FALLBACK
    # =========================================================================
    
    async def _call_ai(self, prompt: str) -> str:
        """Call AI with Anthropic primary, Gemini/Groq fallback. Retries on transient errors."""
        import asyncio as _async
        
        # Try Anthropic first
        if self.anthropic_client:
            try:
                response = await self.anthropic_client.messages.create(
                    model="claude-3-5-sonnet-latest",
                    max_tokens=4000,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                if response.content:
                    logger.info(" Jarvis: Anthropic response received")
                    return response.content[0].text.strip()
            except Exception as e:
                logger.warning(f" Jarvis: Anthropic failed: {e}")

        # Try Gemini if circuit breaker allows
        try:
            from app.intelligence.circuit_breaker import circuit_breaker
            google_healthy = circuit_breaker.is_available("google")
        except Exception:
            circuit_breaker = None
            google_healthy = True

        if self.gemini_model and google_healthy:
            try:
                response = await self.gemini_model.generate_content_async(prompt)
                if response and response.text:
                    if circuit_breaker:
                        circuit_breaker.record_success("google")
                    logger.info(" Jarvis: Gemini response received")
                    return response.text.strip()
            except Exception as e:
                if circuit_breaker:
                    circuit_breaker.record_failure("google", e)
                logger.warning(f" Jarvis: Gemini failed, routing to fallback: {e}")
        elif self.gemini_model and not google_healthy:
            logger.info(" Jarvis: Skipping Gemini (Google provider is in cooldown/tripped)")
        
        # Fallback to Groq with retry
        if self.groq_client:
            for attempt in range(2):
                try:
                    response = await self.groq_client.chat.completions.create(
                        model="openai/gpt-oss-120b",
                        messages=[
                            {"role": "system", "content": "You are Jarvis, an intelligent AI assistant for startup founders. Be helpful, practical, and professional."},
                            {"role": "user", "content": prompt}
                        ],
                        max_tokens=2000,
                        temperature=0.7
                    )
                    if response.choices:
                        logger.info("✅ Jarvis: Groq fallback response received")
                        return response.choices[0].message.content.strip()
                except Exception as e:
                    err_str = str(e)
                    if ("429" in err_str or "503" in err_str) and attempt < 1:
                        await _async.sleep(3)
                        continue
                    logger.error(f"❌ Jarvis: Groq fallback failed: {e}")
                    break

        # Fallback to HuggingFace (4th provider)
        try:
            hf_token = os.getenv("HUGGINGFACE_API_TOKEN", "")
            if hf_token:
                import httpx
                async with httpx.AsyncClient(timeout=30.0) as client:
                    hf_resp = await client.post(
                        "https://router.huggingface.co/v1/chat/completions",
                        headers={"Authorization": f"Bearer {hf_token}", "Content-Type": "application/json"},
                        json={
                            "model": "meta-llama/Llama-3.3-70B-Instruct",
                            "messages": [
                                {"role": "system", "content": "You are Jarvis, an intelligent AI assistant for startup founders."},
                                {"role": "user", "content": prompt[:6000]}
                            ],
                            "max_tokens": 2000,
                            "temperature": 0.7
                        }
                    )
                    if hf_resp.status_code == 200:
                        data = hf_resp.json()
                        text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                        if text:
                            logger.info("✅ Jarvis: HuggingFace fallback response received")
                            return text.strip()
        except Exception as e:
            logger.error(f"❌ Jarvis: HuggingFace fallback failed: {e}")

        # Final Fallback: Simulation Mode (Mock AI)
        if self.simulation_mode:
            logger.warning("💡 AI providers failed. Using Simulation Mode (Mock AI).")
            # We don't have intent/history here, so we provide a general response
            # or try to guess intent from prompt
            return await self._mock_call_ai("general", prompt, [])

        providers_tried = []
        if self.anthropic_client: providers_tried.append("Anthropic")
        if self.gemini_model: providers_tried.append("Gemini")
        if self.groq_client: providers_tried.append("Groq")
        providers_tried.append("HuggingFace")
        
        tried_str = " (Tried: " + ", ".join(providers_tried) + ")" if providers_tried else " (No providers configured)"
        
        return f"I'm having trouble connecting to my AI brain right now. I tried to use {', '.join(providers_tried) if providers_tried else 'AI providers'} but they returned errors or aren't configured. Please check your API keys in the .env file. {tried_str}"

    async def _mock_call_ai(self, intent: str, user_input: str, history: List[Dict]) -> str:
        """Provide realistic mock responses when AI providers are unavailable."""
        logger.warning(f"💡 USING SIMULATION MODE for input: {user_input[:50]}...")
        ui = user_input.lower()
        
        # 1. Outreach/Sales Intent
        if any(kw in ui for kw in ["prospect", "find", "outreach", "sales", "lead"]):
            return (
                "I've initialized the sales pipeline in simulation mode. Since the AI providers are currently unreachable, "
                "I can still help you structure your outreach. \n\n"
                "I recommend targeting: \n"
                "- AI Startup Founders (Series A/B)\n"
                "- Head of Sales at B2B SaaS companies\n\n"
                "Would you like me to show you a template for a cold LinkedIn DM?"
            )
            
        # 2. Marketing/Post Intent
        if any(kw in ui for kw in ["post", "content", "tweet", "write", "generate", "linkedin"]):
            from app.agents.marketing_agent import generate_content_simple
            # Try to extract topic
            topic = user_input.replace("write a post about", "").replace("generate", "").strip() or "FounderOS AI"
            mock_post = generate_content_simple(topic, "linkedin")
            return (
                "I'm currently in Simulation Mode, but I've generated a template-based post for you:\n\n"
                f"{mock_post['content']}\n\n"
                "Hashtags: " + " ".join(mock_post['hashtags']) + "\n\n"
                "Note: Once your API keys are valid, I can generate high-converting, personalized content."
            )
            
        # 3. Research Intent
        if any(kw in ui for kw in ["research", "who is", "competitor", "market"]):
            return (
                "Research module is in Simulation Mode. I've performed a basic Tavily search for you (which is working!):\n\n"
                "Results summary: I found several mentions of the requested topic. However, without LLM access, "
                "I cannot synthesize the deep insights. \n\n"
                "Action: Please check your Anthropic/Gemini keys to enable deep reasoning."
            )
            
        # Default Chat
        return (
            "Hello! I'm Jarvis, your FounderOS Chief of Staff. I'm currently running in **Simulation Mode** "
            "because I cannot connect to Anthropic, Gemini, or Groq (Authentication/Quota Errors). \n\n"
            "You can still navigate the dashboard, manage your CRM, and see how I would normally help you. "
            "To restore my full intelligence, please update your `.env` file with working API keys."
        )


# =============================================================================
# SINGLETON INSTANCE
# =============================================================================

jarvis = JarvisOrchestrator()
