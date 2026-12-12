"""
Database initialization and connection management.
Uses SQLite for local development to ensure persistence without external dependencies.
"""
import sqlite3
import json
from datetime import datetime
from threading import Lock

import os

# Get absolute path to this file's directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# DB file will be in the same directory as this script
DB_PATH = os.path.join(BASE_DIR, "founderos.db")

db_lock = Lock()

def init_db():
    """Initialize the database schema."""
    # Ensure directory exists
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    
    with db_lock:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Create posts table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            content TEXT NOT NULL,
            platform TEXT NOT NULL,
            hashtags TEXT,
            authenticity_score REAL,
            created_at TIMESTAMP,
            status TEXT NOT NULL,
            scheduled_time TIMESTAMP,
            metadata TEXT
        )
        """)
        
        # Create user_profiles table with rich context
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id TEXT PRIMARY KEY,
            name TEXT,
            bio TEXT,
            current_projects TEXT,
            expertise TEXT,
            background TEXT,
            achievements TEXT,
            content_pillars TEXT,
            style_data TEXT NOT NULL DEFAULT '{}',
            founder_stage TEXT DEFAULT 'pre_revenue',
            updated_at TIMESTAMP
        )
        """)
        
        # Create users table for authentication
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT,
            name TEXT,
            avatar_url TEXT,
            auth_provider TEXT DEFAULT 'email',
            google_id TEXT UNIQUE,
            onboarding_completed INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP
        )
        """)
        
        # Create connected_accounts table (for OAuth tokens and webhooks)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS connected_accounts (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            access_token TEXT,
            refresh_token TEXT,
            expires_at TIMESTAMP,
            page_id TEXT,
            channel_id TEXT,
            webhook_url TEXT,
            account_name TEXT,
            account_avatar TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, platform)
        )
        """)
        
        # Create scheduled_posts table (for auto-posting queue)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS scheduled_posts (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            content TEXT NOT NULL,
            image_url TEXT,
            platforms TEXT NOT NULL,
            scheduled_time TIMESTAMP NOT NULL,
            status TEXT DEFAULT 'pending',
            published_at TIMESTAMP,
            error_message TEXT,
            retry_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # =====================================================================
        # PERSONALIZED LEARNING SYSTEM TABLES
        # =====================================================================
        
        # User Memories: Persistent learnings about each user
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_memories (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            memory_type TEXT NOT NULL,
            memory_key TEXT NOT NULL,
            memory_value TEXT NOT NULL,
            confidence REAL DEFAULT 0.5,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, memory_type, memory_key)
        )
        """)
        
        # User Interactions: Full history of AI generations
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_interactions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            interaction_type TEXT NOT NULL,
            input_data TEXT,
            output_data TEXT,
            platform TEXT,
            feedback TEXT,
            edit_distance REAL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # Learning Insights: AI's understanding of the user
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS learning_insights (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            insight_type TEXT NOT NULL,
            insight_data TEXT NOT NULL,
            version INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # =====================================================================
        # JARVIS ORCHESTRATOR TABLES
        # =====================================================================
        
        # Jarvis Conversations: Chat threads
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS jarvis_conversations (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT DEFAULT 'New Conversation',
            summary TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # Jarvis Messages: Individual messages in conversations
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS jarvis_messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            agent_used TEXT,
            intent TEXT,
            metadata TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES jarvis_conversations(id)
        )
        """)
        
        # =====================================================================
        # FOUNDEROS MEMORY LIFECYCLE COLUMNS (safe ALTER TABLE — idempotent)
        # =====================================================================
        lifecycle_columns = [
            ("user_memories", "importance", "TEXT DEFAULT 'Medium'"),
            ("user_memories", "expiry", "TIMESTAMP"),
            ("user_memories", "last_used", "TIMESTAMP"),
            ("user_memories", "verification_status", "TEXT DEFAULT 'AI_Generated'"),
            ("user_memories", "source", "TEXT DEFAULT 'system'"),
            ("user_memories", "confidence_reason", "TEXT"),
        ]
        for table, col, col_type in lifecycle_columns:
            try:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
            except sqlite3.OperationalError:
                pass  # Column already exists — safe to ignore

        # =====================================================================
        # WORKSPACE STATE TABLE (ephemeral "NOW" state)
        # =====================================================================
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS workspace_state (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            state_key TEXT NOT NULL,
            state_value TEXT NOT NULL,
            category TEXT DEFAULT 'general',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, state_key)
        )
        """)

        # =====================================================================
        # MISSION ENGINE PLATFORM (MEP) TABLES
        # =====================================================================
        
        # 1. Missions (Durable Intent)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS missions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            goal TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            mission_context TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # Ensure new mission columns exist in case table was created with old schema
        for col in ['goal TEXT', 'mission_context TEXT']:
            try:
                cursor.execute(f"ALTER TABLE missions ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass
        
        # 2. Executions (First-Class Runs)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS executions (
            id TEXT PRIMARY KEY,
            mission_id TEXT NOT NULL,
            status TEXT DEFAULT 'planning',
            execution_plan TEXT,
            governance_policy TEXT,
            resource_usage TEXT,
            outcome TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            FOREIGN KEY (mission_id) REFERENCES missions(id)
        )
        """)
        
        # 3. Mission Events (Event Sourced Timeline)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS mission_events (
            id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            node_name TEXT,
            payload TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (execution_id) REFERENCES executions(id)
        )
        """)
        
        # 4. Capabilities (Stateless Registry)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS capabilities (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            dependencies TEXT,
            fallback_capabilities TEXT,
            inputs_schema TEXT,
            outputs_schema TEXT
        )
        """)
        
        # 5. Artifacts (Unified Output Shell)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY,
            execution_id TEXT,
            user_id TEXT NOT NULL,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            uri TEXT UNIQUE NOT NULL,
            status TEXT DEFAULT 'draft',
            artifact_manifest TEXT,
            artifact_payload TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (execution_id) REFERENCES executions(id)
        )
        """)
        
        # 6. Artifact Relationships (Relational Edges)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS artifact_relationships (
            id TEXT PRIMARY KEY,
            parent_uri TEXT NOT NULL,
            child_uri TEXT NOT NULL,
            relationship_type TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        # 7. Evidence (Immutable Snapshots)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS evidence (
            id TEXT PRIMARY KEY,
            claim TEXT NOT NULL,
            source TEXT NOT NULL,
            url TEXT,
            confidence REAL,
            provenance TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # 8. Company Brain (Schema-based)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_brain (
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            content TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, category)
        )
        """)

        # 9. User Preferences (UI & Execution)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id TEXT PRIMARY KEY,
            preferences TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # 10. Persistent Tasks Lifecycle (Phase 3)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS persistent_tasks (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            goal TEXT NOT NULL,
            task_type TEXT NOT NULL DEFAULT 'outreach',
            status TEXT NOT NULL DEFAULT 'queued',
            is_degraded INTEGER DEFAULT 0,
            progress REAL DEFAULT 0.0,
            current_step TEXT DEFAULT '',
            deliverable TEXT DEFAULT '{}',
            error_message TEXT DEFAULT '',
            cancellation_requested INTEGER DEFAULT 0,
            retry_count INTEGER DEFAULT 0,
            idempotency_key TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP
        )
        """)

        # 11. Persistent Task Steps
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS persistent_task_steps (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            step_number INTEGER NOT NULL,
            step_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            started_at TIMESTAMP,
            completed_at TIMESTAMP,
            duration_sec REAL DEFAULT 0.0,
            output_summary TEXT DEFAULT '',
            error_log TEXT DEFAULT '',
            FOREIGN KEY (task_id) REFERENCES persistent_tasks(id)
        )
        """)

        # 12. Persistent Task Events (For SSE streaming & reconnect replay)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS persistent_task_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (task_id) REFERENCES persistent_tasks(id)
        )
        """)

        # 13. ATXP Persistent Transactions (Durable side-effect ledger)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS atxp_transactions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            type TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            requires_approval INTEGER DEFAULT 1,
            description TEXT NOT NULL,
            result TEXT,
            error TEXT,
            correlation_id TEXT,
            idempotency_key TEXT UNIQUE,
            action_hash TEXT,
            approved_action_hash TEXT,
            approved_by TEXT,
            approved_at TIMESTAMP,
            proposed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            executed_at TIMESTAMP
        )
        """)

        # Add Phase 4 action_hash columns if table already existed
        for col in [
            'action_hash TEXT',
            'approved_action_hash TEXT',
            'approved_by TEXT',
            'approved_at TIMESTAMP'
        ]:
            try:
                cursor.execute(f"ALTER TABLE atxp_transactions ADD COLUMN {col}")
            except Exception:
                pass

        # 14. Scheduled Follow-ups (Durable drip execution with suppression checks)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS scheduled_followups (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            parent_atxp_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            recipient_email TEXT NOT NULL,
            sequence_step INTEGER NOT NULL,
            day_offset INTEGER NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            scheduled_for TIMESTAMP NOT NULL,
            sent_at TIMESTAMP,
            cancelled_at TIMESTAMP,
            cancellation_reason TEXT,
            idempotency_key TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (task_id) REFERENCES persistent_tasks(id)
        )
        """)
        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_followup_dedup
        ON scheduled_followups (task_id, sequence_step)
        """)

        # Add Phase 5 columns to scheduled_followups if table already existed
        for col in [
            'claim_token TEXT',
            'claimed_at TIMESTAMP',
            'retry_count INTEGER DEFAULT 0',
            'last_error TEXT',
            'message_id TEXT',
            'thread_id TEXT',
            "timezone TEXT DEFAULT 'UTC'",
            'in_doubt INTEGER DEFAULT 0',
        ]:
            try:
                cursor.execute(f"ALTER TABLE scheduled_followups ADD COLUMN {col}")
            except Exception:
                pass


        # 15. Outreach Suppression List (Opt-outs, unsubscribes, replies)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS outreach_suppression_list (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            email TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, email)
        )
        """)

        # =====================================================================
        # STRIPE PROOF-TO-PAY BILLING ENGINE TABLES
        # =====================================================================

        # 16. Billing Customers & Subscriptions
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS billing_customers (
            user_id TEXT PRIMARY KEY,
            stripe_customer_id TEXT UNIQUE,
            stripe_mode TEXT NOT NULL DEFAULT 'test',
            stripe_subscription_id TEXT,
            stripe_subscription_status TEXT DEFAULT 'inactive',
            plan_name TEXT DEFAULT 'FounderOS AI Workforce',
            monthly_base_cents INTEGER DEFAULT 4900,
            included_credits INTEGER DEFAULT 100,
            overage_rate_cents INTEGER DEFAULT 10,
            spending_limit_cents INTEGER DEFAULT 5000,
            approval_threshold_credits INTEGER DEFAULT 20,
            current_period_start TIMESTAMP,
            current_period_end TIMESTAMP,
            test_clock_id TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        existing_billing_columns = {row[1] for row in cursor.execute("PRAGMA table_info(billing_customers)").fetchall()}
        if "stripe_mode" not in existing_billing_columns:
            cursor.execute("ALTER TABLE billing_customers ADD COLUMN stripe_mode TEXT NOT NULL DEFAULT 'test'")

        # 17. Proof-to-Pay Auditable Execution Ledger
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS proof_to_pay_executions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            action_type TEXT NOT NULL,
            task_description TEXT DEFAULT '',
            executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            verification_status TEXT NOT NULL,
            verification_reason TEXT DEFAULT '',
            evidence_type TEXT DEFAULT '',
            evidence_reference TEXT DEFAULT '',
            credits_consumed INTEGER DEFAULT 0,
            billable_amount_cents INTEGER DEFAULT 0,
            stripe_meter_event_name TEXT DEFAULT '',
            stripe_sync_status TEXT DEFAULT 'pending',
            stripe_meter_event_id TEXT DEFAULT '',
            stripe_sync_error TEXT DEFAULT '',
            idempotency_key TEXT UNIQUE,
            correlation_id TEXT DEFAULT '',
            metadata TEXT DEFAULT '{}'
        )
        """)
        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_p2p_user_exec
        ON proof_to_pay_executions (user_id, executed_at DESC)
        """)

        # 18. Credit Reservations (Pre-execution Spending Controls)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS credit_reservations (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            action_type TEXT NOT NULL,
            estimated_credits INTEGER NOT NULL,
            settled_credits INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'reserved',
            correlation_id TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            settled_at TIMESTAMP
        )
        """)

        # 19. Stripe Webhook Idempotency Log
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS stripe_webhook_events (
            event_id TEXT PRIMARY KEY,
            event_type TEXT NOT NULL,
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            payload_summary TEXT DEFAULT ''
        )
        """)

        # 20. Stripe Sandbox Provisioned Catalog Config
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS stripe_catalog_config (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        # Customer revenue is separate from FounderOS subscription billing.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS stripe_connected_businesses (
            user_id TEXT PRIMARY KEY,
            stripe_account_id TEXT NOT NULL UNIQUE,
            stripe_mode TEXT NOT NULL DEFAULT 'test',
            connected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        connected_columns = {row[1] for row in cursor.execute("PRAGMA table_info(stripe_connected_businesses)").fetchall()}
        if "stripe_mode" not in connected_columns:
            cursor.execute("ALTER TABLE stripe_connected_businesses ADD COLUMN stripe_mode TEXT NOT NULL DEFAULT 'test'")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS stripe_connect_states (
            state TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
        """)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS sales_deals (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            prospect_id TEXT,
            company TEXT NOT NULL,
            contact_name TEXT NOT NULL DEFAULT '',
            contact_email TEXT NOT NULL DEFAULT '',
            service TEXT NOT NULL DEFAULT '',
            stage TEXT NOT NULL DEFAULT 'prospect',
            notes TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0,
            currency TEXT NOT NULL DEFAULT 'usd',
            offer_text TEXT NOT NULL DEFAULT '',
            offer_version INTEGER NOT NULL DEFAULT 0,
            approved_version INTEGER,
            payment_method TEXT NOT NULL DEFAULT '',
            stripe_object_id TEXT NOT NULL DEFAULT '',
            payment_url TEXT NOT NULL DEFAULT '',
            paid_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_deals_user ON sales_deals(user_id, updated_at DESC)")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sales_deals_prospect ON sales_deals(user_id, prospect_id) WHERE prospect_id IS NOT NULL")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sales_deals_stripe_object ON sales_deals(stripe_object_id) WHERE stripe_object_id != ''")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_payment_events (
            event_id TEXT PRIMARY KEY,
            deal_id TEXT,
            event_type TEXT NOT NULL,
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_onboarding_tasks (
            id TEXT PRIMARY KEY,
            deal_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            completed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(deal_id, title)
        )
        """)

        conn.commit()
        conn.close()

def get_db_connection():
    """Get a thread-safe database connection."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# Initialize on module load
init_db()
