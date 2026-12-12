# FounderOS-AI — Your Intelligent Co-Founder

## Customer revenue workspace

The **Sales & revenue** tab now tracks deals from prospect to paid client. Founders can import an existing outreach prospect or add a deal, prepare an offer, approve its exact amount and terms, then create a Stripe Checkout link or hosted invoice. The client payment object is created on the connected business account through Stripe Connect; FounderOS's own $49 subscription billing stays in the separate Billing tab.

After a signed Connect webhook confirms a paid Checkout Session or invoice, the deal moves to **Won**, collected revenue updates, and three onboarding tasks are created. A browser redirect alone never marks a payment as received. Payment events are deduplicated and checked against the account, Stripe object ID, amount, and currency.

Add the variables in [`backend/.env.customer-revenue.example`](backend/.env.customer-revenue.example) to `backend/.env`. Register the Connect redirect URI in Stripe and configure a **Connect webhook** at `/api/v1/customer-revenue/webhook` for `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `invoice.paid`. Keep the existing platform billing webhook and secret separate. Use Stripe test mode until the end-to-end flow is verified with your account.

The current workspace supports one connected Stripe account per founder. Email/LinkedIn execution and FounderOS subscription metering remain in their existing modules; this feature connects their prospect records to deal and payment tracking. Follow the [Stripe launch guide](STRIPE_LAUNCH_GUIDE.md) for account setup, webhooks, and deployment gates.

> An AI-native startup operating system powered by a multi-agent architecture with formal inter-agent protocols.

## 🏗️ Architecture

FounderOS is built on a **multi-agent constellation** orchestrated by **Jarvis**, the central AI brain. Agents communicate via two formal protocols:

### 🔗 ACP: Agent Communication Protocol
Standardized message envelopes for all agent-to-agent communication. Every interaction is logged, traceable, and auditable.

```
Jarvis ──→ Research Agent ──→ Writer Agent ──→ Critic Agent ──→ Validator Agent
  ↑              │                │               │                  │
  └──────────────┴────────────────┴───────────────┴──────────────────┘
                        (ACP Messages with correlation IDs)
```

### ⚡ ATXP: Agent Transaction & Execution Protocol
Governs real-world side-effects (emails, LinkedIn posts, DB writes). Every action with consequences is:
1. **Proposed** → by an agent
2. **Validated** → by security checks
3. **Executed** → deterministically
4. **Audited** → logged in the transaction ledger

## 🤖 Agent Constellation

| Agent | Role | Status |
|-------|------|--------|
| **Jarvis** | Orchestrator — routes intents to specialists | ✅ Live |
| **Research Agent** | Deep prospect research via Tavily + web scraping | ✅ Live |
| **Writer Agent** | Hyper-personalized cold email generation | ✅ Live |
| **Critic Agent** | Hallucination detection + quality scoring | ✅ Live |
| **Validator Agent** | LLM firewall — blocks harmful/off-brand content | ✅ Live |
| **Context Compactor** | Summarizes relationship history for follow-ups | ✅ Live |
| **Sales Agent** | V2 Deep Research lead generation | ✅ Live |
| **Marketing Agent** | LinkedIn/Discord content creation | ✅ Live |

## 🚀 Core Workflows

### 1. Lead Generation (V2 Deep Research)
```
User: "Find AI SaaS founders in New York"
  → Jarvis (intent: SALES_TASK)
    → ACP Handoff → Sales Agent
      → Tavily Search → "About Us" page scraping → Gemini extraction
      → Email guess + SMTP verification
      → LinkedIn profile discovery
    → ACP Response → Jarvis
  → ATXP: Save prospect transactions
  → Rich Contact Cards displayed to user
```

### 2. Email Outreach (Reflexion Pipeline)
```
User: "Draft cold emails for my prospects"
  → Jarvis (intent: OUTREACH_EMAIL)
    → ACP: Jarvis → Research Agent (enrich prospect)
    → ACP: Research → Writer Agent (draft email)
    → ACP: Writer → Critic Agent (evaluate + score)
      → Reflexion Loop (max 3 iterations)
    → ACP: Critic → Validator Agent (firewall check)
  → HITL Approval Queue
  → User says "Send them"
  → ATXP: Email send transactions via Gmail API
```

### 3. LinkedIn Auto-Post
```
User: "Write a LinkedIn post about AI trends"
  → Jarvis → Marketing Agent (generates content)
  → User says "Post it"
  → ATXP: LinkedIn post transaction via HTTP cookies
  → Published to LinkedIn
```

## 🛠️ Tech Stack

| Component | Technology |
|-----------|-----------|
| Backend | FastAPI + Python |
| AI Models | Gemini 2.0 Flash (primary) + Groq/Llama 3.3 (fallback) |
| Search | Tavily API |
| Email | Gmail OAuth 2.1 + SMTP verification |
| LinkedIn | Direct HTTP with session cookies |
| Database | SQLite (local) |
| Memory | Mem0 (Semantic + Episodic) |
| Frontend | React + Vite |

## 📦 Setup

```bash
cd backend
pip install -r requirements.txt

# Create .env with:
# GOOGLE_API_KEY=your_gemini_key
# GROQ_API_KEY=your_groq_key
# TAVILY_API_KEY=your_tavily_key
# LINKEDIN_LI_AT=your_linkedin_cookie
# LINKEDIN_JSESSIONID=your_linkedin_csrf

python main.py  # Starts on port 8000
```

## 📁 Project Structure

```
backend/
├── app/
│   ├── agents/
│   │   ├── jarvis.py              # 🤖 Central Orchestrator
│   │   ├── protocols.py           # 🔗 ACP + ⚡ ATXP definitions
│   │   ├── outreach_graph.py      # Pipeline: Research→Writer→Critic→Validator
│   │   ├── research_agent.py      # Deep prospect research
│   │   ├── outreach_writer_agent.py  # AI email writer
│   │   ├── critic_agent.py        # Hallucination detector
│   │   ├── validator_agent.py     # Security firewall
│   │   └── context_compactor.py   # Relationship summarizer
│   ├── services/
│   │   ├── email_outreach_service.py  # ProspectManager + Mem0
│   │   ├── email_sender.py        # Gmail API sender
│   │   ├── linkedin_http.py       # LinkedIn HTTP poster
│   │   └── trace_logger.py        # Pipeline observability
│   └── api/endpoints/
│       ├── jarvis_endpoints.py    # Chat API
│       └── outreach.py            # Email outreach API
├── skills/
│   └── lead_generation/
│       └── find_founders/scripts/
│           ├── deep_research_leads.py  # V2 Orchestrator
│           ├── search_leads.py         # Tavily search
│           ├── scrape_company.py       # Smart web scraper
│           ├── guess_and_verify_email.py  # Email verification
│           ├── save_to_memory.py       # Database persistence
│           └── handoff_to_outreach.py  # Agent-to-Agent bridge
└── main.py
```
