import { LucideIcon } from 'lucide-react';

export interface NavItem {
  label: string;
  href: string;
}

export interface Feature {
  title: string;
  description: string;
  icon: LucideIcon;
  colSpan?: number;
}

export interface Agent {
  title: string;
  role: string;
  description: string;
  icon: LucideIcon;
  color: string;
}

export interface Testimonial {
  name: string;
  role: string;
  company: string;
  content: string;
  rating: number;
  image?: string;
}

export interface PricingFeature {
  text: string;
  included: boolean;
}

// ─── Dashboard Types ────────────────────────────────────────────────

export type TaskStatus = 'running' | 'completed' | 'queued' | 'failed' | 'waiting_for_approval' | 'cancelled';

export interface PersistentTaskStep {
  id: string;
  task_id: string;
  step_number: number;
  step_name: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped';
  started_at?: string;
  completed_at?: string;
  duration_sec: number;
  output_summary: string;
  error_log?: string;
}

export interface PersistentTaskDeliverable {
  type: string;
  target?: {
    company: string;
    person: string;
    role: string;
    recipient_email?: string;
  };
  email_draft?: {
    subject: string;
    body: string;
    cta?: string;
    strategic_hook?: string;
  };
  followups?: Array<{ day: number; subject: string; body: string }>;
  critique?: {
    verdict: string;
    overall_score: number;
    personalization_score?: number;
    hallucination_score?: number;
    clarity_score?: number;
    cta_score?: number;
    strengths?: string[];
    feedback?: string;
  };
  grounding?: {
    is_grounded: boolean;
    grounding_score: number;
    supported_claims: string[];
    conflicting_facts: string[];
    unsupported_claims: string[];
  };
  prospect_research?: {
    company_summary?: string;
    sources_used?: string[];
    evidence_coverage_score?: number;
  };
  engagement_strategy?: {
    chosen_strategy?: string;
    primary_goal?: string;
    recommended_channel?: string;
  };
  atxp_transaction_id?: string;
  is_user_edited?: boolean;
  recipient_email?: string;
  is_blocked?: boolean;
  blocker?: string;
  blocker_reason?: string;
  missing_fields?: string[];
  validation_errors?: string[];
  contact_discovery?: {
    discovered_email?: string;
    target_person?: string;
    target_company?: string;
    official_domain?: string;
    source_url?: string;
    discovery_method?: string;
    verification_status?: string;
    confidence_score?: number;
    is_usable?: boolean;
    mx_records_found?: boolean;
    details?: string;
    attempts?: Array<{
      strategy: string;
      query_or_target: string;
      outcome: string;
      details: string;
      duration_ms: number;
    }>;
  };
}

export interface PersistentTask {
  id: string;
  user_id: string;
  goal: string;
  task_type: string;
  status: TaskStatus;
  is_degraded: boolean;
  progress: number;
  current_step: string;
  deliverable: PersistentTaskDeliverable;
  error_message: string;
  cancellation_requested: boolean;
  retry_count: number;
  idempotency_key?: string;
  created_at: string;
  updated_at: string;
  completed_at?: string;
  steps: PersistentTaskStep[];
}

export interface TaskStep {
  id: string;
  label: string;
  status: TaskStatus;
  outputPreview?: string;
  timeTaken?: string;
  logs?: string[];
}

export interface Task {
  id: string;
  name: string;
  goal: string;
  status: TaskStatus;
  progress: number; // 0-100
  lastAction: string;
  createdAt: string;
  steps: TaskStep[];
}

export interface AgentInfo {
  id: string;
  name: string;
  activeTasks: number;
  successRate: number; // 0-100
  recentOutput: string;
  icon: string; // emoji or icon key
}

export interface InsightMetric {
  id: string;
  label: string;
  value: string;
  trend?: string; // e.g. "+12%"
  trendUp?: boolean;
}

export interface Integration {
  id: string;
  name: string;
  icon: string;
  connected: boolean;
  description?: string;
}

export interface ActivityItem {
  id: string;
  title: string;
  description: string;
  time: string;
  type: 'task' | 'agent' | 'system' | 'milestone';
}