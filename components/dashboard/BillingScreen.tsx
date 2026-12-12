import React, { useState, useEffect, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  CreditCard, ShieldCheck, CheckCircle2, AlertTriangle, XCircle,
  RefreshCw, ExternalLink, Clock, Filter, ChevronDown, ChevronRight,
  Sparkles, Mail, Users, Linkedin, Lock, Sliders, Receipt, Play
} from 'lucide-react';
import { useAuth } from '../AuthContext';

const API_ORIGIN = ((import.meta as any).env?.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/$/, '');
const API_BASE = `${API_ORIGIN}/api/v1/billing`;

interface AgentBreakdown {
  action_type: string;
  agent_label: string;
  credits_per_unit: number;
  unit_value_cents: number;
  verified_count: number;
  non_billable_count: number;
  credits_consumed: number;
  gross_value_cents: number;
}

interface BillingSummary {
  user_id: string;
  subscription_status: string;
  stripe_customer_id?: string | null;
  stripe_subscription_id?: string | null;
  plan_name: string;
  monthly_base_cents: number;
  included_credits: number;
  credits_used: number;
  reserved_credits: number;
  remaining_included_credits: number;
  overage_credits: number;
  overage_rate_cents: number;
  overage_charges_cents: number;
  projected_total_cents: number;
  spending_limit_cents: number;
  approval_threshold_credits: number;
  verified_executions: number;
  non_billable_executions: number;
  saved_from_non_billable_cents: number;
  agent_breakdown: AgentBreakdown[];
  stripe_sandbox_configured: boolean;
  stripe_webhook_configured: boolean;
  stripe_mode: 'test' | 'live';
}

interface LedgerRow {
  id: string;
  agent_name: string;
  action_type: string;
  task_description: string;
  executed_at: string;
  verification_status: string;
  verification_reason: string;
  evidence_type: string;
  evidence_reference: string;
  credits_consumed: number;
  billable_amount_cents: number;
  stripe_meter_event_name: string;
  stripe_sync_status: string;
  stripe_meter_event_id: string;
  stripe_sync_error: string;
  idempotency_key: string;
  correlation_id: string;
  metadata?: Record<string, any>;
}

const fmtUSD = (cents: number) => `$${(cents / 100).toFixed(2)}`;

const STATUS_BADGE: Record<string, { label: string; color: string; bg: string }> = {
  verified:     { label: 'Verified',     color: '#10B981', bg: 'rgba(16,185,129,0.12)' },
  failed:       { label: 'Failed ($0)',  color: '#EF4444', bg: 'rgba(239,68,68,0.12)' },
  duplicate:    { label: 'Duplicate ($0)', color: '#F59E0B', bg: 'rgba(245,158,11,0.12)' },
  unauthorized: { label: 'Unauthorized', color: '#EF4444', bg: 'rgba(239,68,68,0.12)' },
  incomplete:   { label: 'No Proof ($0)', color: '#9CA3AF', bg: 'rgba(156,163,175,0.12)' },
};

const SYNC_BADGE: Record<string, { label: string; color: string }> = {
  synced:       { label: 'Synced to Stripe', color: '#10B981' },
  pending:      { label: 'Pending Sync',     color: '#F59E0B' },
  failed:       { label: 'Sync Failed',      color: '#EF4444' },
  not_billable: { label: 'Not Billed',       color: '#6B7280' },
};

const BillingScreen: React.FC = () => {
  const { user, token } = useAuth();
  const userId = user?.id || '';
  const authHeaders = useCallback((): Record<string, string> => (
    token ? { Authorization: `Bearer ${token}` } : {}
  ), [token]);

  const [summary, setSummary] = useState<BillingSummary | null>(null);
  const [ledger, setLedger] = useState<LedgerRow[]>([]);
  const [invoicePreview, setInvoicePreview] = useState<any>(null);
  const [reconciliation, setReconciliation] = useState<any>(null);
  const [invoices, setInvoices] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Filters
  const [agentFilter, setAgentFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  // Spending controls form
  const [limitDollars, setLimitDollars] = useState('50.00');
  const [thresholdCredits, setThresholdCredits] = useState('20');

  const showToast = (type: 'success' | 'error', text: string) => {
    setToast({ type, text });
    setTimeout(() => setToast(null), 5000);
  };

  const loadAll = useCallback(async () => {
    if (!userId) return;
    setLoading(true);
    try {
      const params = new URLSearchParams({ agent: agentFilter, status: statusFilter });
      if (dateFrom) params.set('date_from', dateFrom);
      if (dateTo) params.set('date_to', dateTo);

      const [sumRes, ledRes, invRes, histRes] = await Promise.all([
        fetch(`${API_BASE}/summary/${userId}`, { headers: authHeaders() }),
        fetch(`${API_BASE}/ledger/${userId}?${params.toString()}`, { headers: authHeaders() }),
        fetch(`${API_BASE}/invoice-preview/${userId}`, { headers: authHeaders() }),
        fetch(`${API_BASE}/history/${userId}`, { headers: authHeaders() }),
      ]);

      if (sumRes.ok) {
        const s: BillingSummary = await sumRes.json();
        setSummary(s);
        setLimitDollars((s.spending_limit_cents / 100).toFixed(2));
        setThresholdCredits(String(s.approval_threshold_credits));
      }
      if (ledRes.ok) {
        const l = await ledRes.json();
        setLedger(l.executions || []);
      }
      if (invRes.ok) {
        const ip = await invRes.json();
        setInvoicePreview(ip.invoice_preview);
        setReconciliation(ip.reconciliation);
      }
      if (histRes.ok) {
        const h = await histRes.json();
        setInvoices(h.invoices || []);
      }
    } catch (err) {
      console.error('Failed to load billing data:', err);
    } finally {
      setLoading(false);
    }
  }, [userId, agentFilter, statusFilter, dateFrom, dateTo]);

  useEffect(() => {
    // Check if returning from Stripe Checkout
    const urlParams = new URLSearchParams(window.location.search);
    const sessionId = urlParams.get('checkout_session_id');
    if (sessionId && userId) {
      fetch(`${API_BASE}/checkout/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ session_id: sessionId, user_id: userId }),
      })
        .then(async (response) => {
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(data.detail || 'Subscription verification failed');
          showToast('success', 'Stripe subscription verified and synced.');
          window.history.replaceState({}, '', window.location.pathname);
          loadAll();
        })
        .catch((cause) => { showToast('error', (cause as Error).message); loadAll(); });
    } else {
      loadAll();
    }
  }, [userId, loadAll]);

  const handleCheckout = async () => {
    if (!userId) return;
    setActionBusy('checkout');
    try {
      const origin = window.location.origin;
      const res = await fetch(`${API_BASE}/checkout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          user_id: userId,
          email: user?.email || '',
          name: user?.name || '',
          success_url: `${origin}/dashboard?checkout_session_id={CHECKOUT_SESSION_ID}`,
          cancel_url: `${origin}/dashboard`,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Checkout failed');
      window.location.href = data.checkout_url;
    } catch (err: any) {
      showToast('error', err.message || 'Could not start Stripe Checkout');
    } finally {
      setActionBusy(null);
    }
  };

  const handlePortal = async () => {
    if (!userId) return;
    setActionBusy('portal');
    try {
      const res = await fetch(`${API_BASE}/portal`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ user_id: userId, return_url: `${window.location.origin}/dashboard` }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Portal failed');
      window.location.href = data.portal_url;
    } catch (err: any) {
      showToast('error', err.message || 'Could not open Stripe Customer Portal');
    } finally {
      setActionBusy(null);
    }
  };

  const handleSaveControls = async () => {
    if (!userId) return;
    setActionBusy('controls');
    try {
      const cents = Math.max(0, Math.round(parseFloat(limitDollars || '0') * 100));
      const thresh = Math.max(1, parseInt(thresholdCredits || '20', 10));
      const res = await fetch(`${API_BASE}/spending-controls/${userId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          spending_limit_cents: cents,
          approval_threshold_credits: thresh,
        }),
      });
      if (!res.ok) throw new Error('Failed to save spending controls');
      showToast('success', 'Spending limits and approval threshold updated.');
      await loadAll();
    } catch (err: any) {
      showToast('error', err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const handleDemoMission = async () => {
    if (!userId) return;
    setActionBusy('demo');
    try {
      const res = await fetch(`${API_BASE}/demo-mission/${userId}`, { method: 'POST', headers: authHeaders() });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Demo mission failed');
      showToast('success', data.message);
      await loadAll();
    } catch (err: any) {
      showToast('error', err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const handleTestClock = async () => {
    if (!userId) return;
    setActionBusy('clock');
    try {
      const res = await fetch(`${API_BASE}/test-clock-renewal/${userId}`, { method: 'POST', headers: authHeaders() });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Test clock failed');
      showToast('success', `${data.message} (${data.test_clock_id})`);
      await loadAll();
    } catch (err: any) {
      showToast('error', err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const handleRetrySync = async () => {
    if (!userId) return;
    setActionBusy('retry');
    try {
      const res = await fetch(`${API_BASE}/retry-sync/${userId}`, { method: 'POST', headers: authHeaders() });
      const data = await res.json();
      showToast('success', `Retried ${data.retried} event(s), ${data.succeeded} synced to Stripe.`);
      await loadAll();
    } catch (err: any) {
      showToast('error', err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const isSubscribed = summary?.subscription_status === 'active' || summary?.subscription_status === 'trialing';
  const creditPct = summary ? Math.min(100, Math.round((summary.credits_used / Math.max(1, summary.included_credits)) * 100)) : 0;
  const failedSyncCount = ledger.filter((r) => r.stripe_sync_status === 'failed').length;

  return (
    <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Toast Notification */}
      <AnimatePresence>
        {toast && (
          <motion.div
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -12 }}
            style={{
              padding: '12px 18px',
              borderRadius: 12,
              background: toast.type === 'success' ? 'rgba(16,185,129,0.15)' : 'rgba(239,68,68,0.15)',
              border: `1px solid ${toast.type === 'success' ? 'rgba(16,185,129,0.35)' : 'rgba(239,68,68,0.35)'}`,
              color: toast.type === 'success' ? '#34D399' : '#F87171',
              fontSize: 13,
              fontWeight: 500,
              display: 'flex',
              alignItems: 'center',
              gap: 10,
            }}
          >
            {toast.type === 'success' ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
            {toast.text}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Header */}
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 16 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <h1 style={{ fontSize: 26, fontWeight: 800, fontFamily: "'Plus Jakarta Sans', sans-serif", letterSpacing: '-0.02em', margin: 0 }}>
              Billing & Proof-to-Pay
            </h1>
            <span style={{
              fontSize: 11, fontWeight: 700, padding: '3px 10px', borderRadius: 999,
              background: 'rgba(139,92,246,0.15)', color: '#A78BFA', border: '1px solid rgba(139,92,246,0.3)',
            }}>
              Stripe {summary?.stripe_mode === 'live' ? 'Live' : 'Test'}
            </span>
          </div>
          <p style={{ margin: '6px 0 0', fontSize: 13, color: 'hsl(var(--muted-foreground))' }}>
            Every task has proof. Every dollar has a reason. Pay only for verified prospects, sent emails, and published LinkedIn posts.
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
          {summary?.stripe_mode !== 'live' && <button
            onClick={handleDemoMission}
            disabled={!!actionBusy}
            style={{
              padding: '9px 14px', borderRadius: 10, fontSize: 13, fontWeight: 600, cursor: 'pointer',
              background: 'hsl(var(--card))', color: 'hsl(var(--foreground))',
              border: '1px solid hsl(var(--border))', display: 'flex', alignItems: 'center', gap: 7,
            }}
            title="Runs a clearly tagged simulated mission showing verified vs failed/duplicate $0.00 billing"
          >
            <Play size={14} /> {actionBusy === 'demo' ? 'Simulating...' : 'Run Demo Mission (Sim)'}
          </button>}

          {summary?.stripe_mode !== 'live' && <button
            onClick={handleTestClock}
            disabled={!!actionBusy}
            style={{
              padding: '9px 14px', borderRadius: 10, fontSize: 13, fontWeight: 600, cursor: 'pointer',
              background: 'hsl(var(--card))', color: 'hsl(var(--foreground))',
              border: '1px solid hsl(var(--border))', display: 'flex', alignItems: 'center', gap: 7,
            }}
          >
            <Clock size={14} /> {actionBusy === 'clock' ? 'Advancing...' : 'Test Clock Renewal'}
          </button>}

          {isSubscribed ? (
            <button
              onClick={handlePortal}
              disabled={!!actionBusy}
              style={{
                padding: '9px 16px', borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: 'pointer',
                background: 'linear-gradient(135deg, #8B5CF6, #6366F1)', color: '#fff', border: 'none',
                display: 'flex', alignItems: 'center', gap: 7,
              }}
            >
              <CreditCard size={15} /> {actionBusy === 'portal' ? 'Opening...' : 'Manage Subscription'}
            </button>
          ) : (
            <button
              onClick={handleCheckout}
              disabled={!!actionBusy}
              style={{
                padding: '9px 16px', borderRadius: 10, fontSize: 13, fontWeight: 700, cursor: 'pointer',
                background: 'linear-gradient(135deg, #10B981, #059669)', color: '#fff', border: 'none',
                display: 'flex', alignItems: 'center', gap: 7,
              }}
            >
              <Sparkles size={15} /> {actionBusy === 'checkout' ? 'Redirecting...' : 'Activate Plan ($49/mo)'}
            </button>
          )}
        </div>
      </div>

      {summary && !summary.stripe_webhook_configured && (
        <div role="status" style={{ padding: '14px 16px', border: '1px solid rgba(245,158,11,.38)', borderRadius: 12, background: 'rgba(245,158,11,.09)', color: '#FBBF24', fontSize: 13, lineHeight: 1.5 }}>
          <strong>Subscription webhook setup needed.</strong> Checkout can open, but renewals and payment failures cannot sync automatically until the Stripe platform webhook and signing secret are configured.
        </div>
      )}

      {/* Top KPI Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: 16 }}>
        {/* Card 1: Subscription */}
        <div className="glass-panel" style={{ padding: 20, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <span style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>SUBSCRIPTION STATUS</span>
            <span style={{
              fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 999, textTransform: 'uppercase',
              background: isSubscribed ? 'rgba(16,185,129,0.15)' : 'rgba(245,158,11,0.15)',
              color: isSubscribed ? '#34D399' : '#FBBF24',
            }}>
              {summary?.subscription_status || 'inactive'}
            </span>
          </div>
          <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
            {fmtUSD(summary?.monthly_base_cents ?? 4900)}<span style={{ fontSize: 13, fontWeight: 500, color: 'hsl(var(--muted-foreground))' }}>/mo</span>
          </div>
          <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', marginTop: 6 }}>
            {summary?.plan_name || 'FounderOS AI Workforce'} • 100 credits included
          </div>
        </div>

        {/* Card 2: Credit Allowance */}
        <div className="glass-panel" style={{ padding: 20, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <span style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>MONTHLY CREDITS</span>
            <span style={{ fontSize: 12, fontWeight: 700, color: '#059669' }}>
              {summary?.remaining_included_credits ?? 100} remaining
            </span>
          </div>
          <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
            {summary?.credits_used ?? 0} <span style={{ fontSize: 14, fontWeight: 500, color: 'hsl(var(--muted-foreground))' }}>/ {summary?.included_credits ?? 100}</span>
          </div>
          <div style={{ height: 6, borderRadius: 999, background: 'hsl(var(--secondary))', marginTop: 10, overflow: 'hidden' }}>
            <div style={{ width: `${creditPct}%`, height: '100%', background: 'linear-gradient(90deg, #10B981, #8B5CF6)', borderRadius: 999 }} />
          </div>
        </div>

        {/* Card 3: Additional Usage & Protection */}
        <div className="glass-panel" style={{ padding: 20, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <span style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>ADDITIONAL USAGE ($0.10/CR)</span>
            <ShieldCheck size={16} color="#10B981" />
          </div>
          <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
            {fmtUSD(summary?.overage_charges_cents ?? 0)}
          </div>
          <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', marginTop: 6 }}>
            {summary?.overage_credits ?? 0} overage credits • {summary?.non_billable_executions ?? 0} failed/dup blocked ($0.00)
          </div>
        </div>

        {/* Card 4: Upcoming Stripe Invoice Preview */}
        <div className="glass-panel" style={{ padding: 20, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <span style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>UPCOMING STRIPE INVOICE</span>
            <span style={{
              fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 999,
              background: reconciliation?.is_reconciled ? 'rgba(16,185,129,0.15)' : 'rgba(245,158,11,0.15)',
              color: reconciliation?.is_reconciled ? '#34D399' : '#FBBF24',
            }}>
              {reconciliation?.is_reconciled ? 'Reconciled' : 'Pending Sub'}
            </span>
          </div>
          <div style={{ fontSize: 28, fontWeight: 800, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
            {fmtUSD(invoicePreview?.total_due_cents ?? summary?.projected_total_cents ?? 4900)}
          </div>
          <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', marginTop: 6 }}>
            Source: {invoicePreview?.source === 'stripe_live' ? 'Stripe live preview' : invoicePreview?.source === 'stripe_test' ? 'Stripe test preview' : 'Estimated (activate plan for a Stripe preview)'}
          </div>
        </div>
      </div>

      {/* Middle Row: Usage by AI Agent + Intelligent Spending Controls */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16 }}>
        {/* Agent Breakdown */}
        <div className="glass-panel" style={{ padding: 22, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
          <h2 style={{ fontSize: 15, fontWeight: 700, margin: '0 0 14px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <Receipt size={16} color="#A78BFA" /> Usage Breakdown by AI Agent
          </h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              { key: 'prospect_discovery', label: 'Prospect Discovery', rate: '2 credits ($0.20)', icon: Users },
              { key: 'email_send', label: 'Email Outreach', rate: '1 credit ($0.10)', icon: Mail },
              { key: 'linkedin_post', label: 'LinkedIn Publishing', rate: '10 credits ($1.00)', icon: Linkedin },
            ].map((item) => {
              const found = summary?.agent_breakdown.find((a) => a.action_type === item.key);
              const Icon = item.icon;
              return (
                <div
                  key={item.key}
                  style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    padding: '12px 14px', borderRadius: 12, background: 'hsl(var(--secondary))',
                    border: '1px solid hsl(var(--border))',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <div style={{ padding: 8, borderRadius: 10, background: 'rgba(139,92,246,0.12)', color: '#A78BFA' }}>
                      <Icon size={16} />
                    </div>
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 600 }}>{item.label}</div>
                      <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>{item.rate} per verified execution</div>
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: 14, fontWeight: 700 }}>
                      {found?.verified_count ?? 0} verified ({found?.credits_consumed ?? 0} cr)
                    </div>
                    <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>
                      Value: {fmtUSD(found?.gross_value_cents ?? 0)} • {found?.non_billable_count ?? 0} skipped
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Spending Controls & Billing History */}
        <div className="glass-panel" style={{ padding: 22, borderRadius: 16, border: '1px solid hsl(var(--border))', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div>
            <h2 style={{ fontSize: 15, fontWeight: 700, margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8 }}>
              <Sliders size={16} color="#10B981" /> Intelligent Spending Controls
            </h2>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>
                  Monthly Overage Limit ($)
                </label>
                <input
                  type="number"
                  step="1"
                  min="0"
                  value={limitDollars}
                  onChange={(e) => setLimitDollars(e.target.value)}
                  style={{
                    width: '100%', padding: '9px 12px', borderRadius: 10, fontSize: 13,
                    background: 'hsl(var(--secondary))', color: 'hsl(var(--foreground))',
                    border: '1px solid hsl(var(--border))',
                  }}
                />
              </div>
              <div>
                <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>
                  Approval Threshold (credits)
                </label>
                <input
                  type="number"
                  min="1"
                  value={thresholdCredits}
                  onChange={(e) => setThresholdCredits(e.target.value)}
                  style={{
                    width: '100%', padding: '9px 12px', borderRadius: 10, fontSize: 13,
                    background: 'hsl(var(--secondary))', color: 'hsl(var(--foreground))',
                    border: '1px solid hsl(var(--border))',
                  }}
                />
              </div>
            </div>
            <button
              onClick={handleSaveControls}
              disabled={!!actionBusy}
              style={{
                marginTop: 12, padding: '8px 14px', borderRadius: 10, fontSize: 12, fontWeight: 600, cursor: 'pointer',
                background: 'rgba(16,185,129,0.15)', color: '#34D399', border: '1px solid rgba(16,185,129,0.3)',
              }}
            >
              {actionBusy === 'controls' ? 'Saving...' : 'Save Spending Controls'}
            </button>
          </div>

          <div style={{ borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 8 }}>Stripe Billing History</div>
            {invoices.length === 0 ? (
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>
                No Stripe invoices yet. Activate your subscription or run a Test Clock renewal to generate invoices.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 110, overflowY: 'auto' }}>
                {invoices.map((inv) => (
                  <div key={inv.id} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '6px 8px', borderRadius: 8, background: 'rgba(255,255,255,0.03)' }}>
                    <span>{inv.number || inv.id} • <strong>{inv.status}</strong></span>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      {fmtUSD(inv.amount_paid_cents || inv.amount_due_cents)}
                      {inv.hosted_invoice_url && (
                        <a href={inv.hosted_invoice_url} target="_blank" rel="noreferrer" style={{ color: '#A78BFA' }}>
                          <ExternalLink size={12} />
                        </a>
                      )}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Auditable Execution Ledger */}
      <div className="glass-panel" style={{ padding: 22, borderRadius: 16, border: '1px solid hsl(var(--border))' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 16 }}>
          <div>
            <h2 style={{ fontSize: 16, fontWeight: 700, margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
              <Lock size={16} color="#10B981" /> Auditable Proof-of-Work Execution Ledger
            </h2>
            <p style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', margin: '4px 0 0' }}>
              Inspect the exact verification evidence behind every charge. Failed and duplicate executions are $0.00.
            </p>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            {failedSyncCount > 0 && (
              <button
                onClick={handleRetrySync}
                disabled={!!actionBusy}
                style={{
                  padding: '7px 12px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: 'pointer',
                  background: 'rgba(239,68,68,0.15)', color: '#F87171', border: '1px solid rgba(239,68,68,0.3)',
                  display: 'flex', alignItems: 'center', gap: 6,
                }}
              >
                <RefreshCw size={12} /> Retry {failedSyncCount} Failed Sync
              </button>
            )}
            <select
              value={agentFilter}
              onChange={(e) => setAgentFilter(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, fontSize: 12, background: 'hsl(var(--card))', color: 'hsl(var(--foreground))', border: '1px solid hsl(var(--border))' }}
            >
              <option value="all">All Agents</option>
              <option value="prospect_discovery">Prospect Discovery</option>
              <option value="email_send">Email Outreach</option>
              <option value="linkedin_post">LinkedIn Publishing</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 8, fontSize: 12, background: 'hsl(var(--card))', color: 'hsl(var(--foreground))', border: '1px solid hsl(var(--border))' }}
            >
              <option value="all">All Statuses</option>
              <option value="verified">Verified</option>
              <option value="failed">Failed</option>
              <option value="duplicate">Duplicate</option>
              <option value="incomplete">Incomplete</option>
              <option value="unauthorized">Unauthorized</option>
            </select>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              style={{ padding: '6px 10px', borderRadius: 8, fontSize: 12, background: 'hsl(var(--card))', color: 'hsl(var(--foreground))', border: '1px solid hsl(var(--border))' }}
            />
            <button
              onClick={loadAll}
              style={{ padding: '7px 10px', borderRadius: 8, fontSize: 12, background: 'hsl(var(--secondary))', color: 'hsl(var(--foreground))', border: '1px solid hsl(var(--border))', cursor: 'pointer' }}
            >
              <RefreshCw size={13} />
            </button>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid hsl(var(--border))', textAlign: 'left', color: 'hsl(var(--muted-foreground))', fontSize: 11, textTransform: 'uppercase' }}>
                <th style={{ padding: '10px 8px' }}></th>
                <th style={{ padding: '10px 8px' }}>Agent</th>
                <th style={{ padding: '10px 8px' }}>Task Performed</th>
                <th style={{ padding: '10px 8px' }}>Verification Evidence</th>
                <th style={{ padding: '10px 8px' }}>Status</th>
                <th style={{ padding: '10px 8px' }}>Credits</th>
                <th style={{ padding: '10px 8px' }}>Charge</th>
                <th style={{ padding: '10px 8px' }}>Stripe Sync</th>
              </tr>
            </thead>
            <tbody>
              {loading && ledger.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ padding: 24, textAlign: 'center', color: 'hsl(var(--muted-foreground))' }}>
                    Loading execution ledger...
                  </td>
                </tr>
              ) : ledger.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ padding: 28, textAlign: 'center', color: 'hsl(var(--muted-foreground))' }}>
                    No executions recorded yet. Ask Jarvis to find prospects, send an email, or publish on LinkedIn — or click "Run Demo Mission (Sim)" above.
                  </td>
                </tr>
              ) : (
                ledger.map((row) => {
                  const st = STATUS_BADGE[row.verification_status] || STATUS_BADGE.incomplete;
                  const sy = SYNC_BADGE[row.stripe_sync_status] || SYNC_BADGE.pending;
                  const isOpen = expandedId === row.id;
                  const isSim = Boolean(row.metadata?.is_demo_simulation);
                  return (
                    <React.Fragment key={row.id}>
                      <tr
                        onClick={() => setExpandedId(isOpen ? null : row.id)}
                        style={{ borderBottom: '1px solid hsl(var(--border))', cursor: 'pointer' }}
                      >
                        <td style={{ padding: '12px 8px', width: 24 }}>
                          {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                        </td>
                        <td style={{ padding: '12px 8px', fontWeight: 600 }}>{row.agent_name}</td>
                        <td style={{ padding: '12px 8px', maxWidth: 280 }}>
                          <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                            {isSim && (
                              <span style={{ fontSize: 10, padding: '1px 6px', borderRadius: 4, background: 'rgba(139,92,246,0.2)', color: '#C4B5FD', marginRight: 6 }}>
                                SIM
                              </span>
                            )}
                            {row.task_description}
                          </div>
                        </td>
                        <td style={{ padding: '12px 8px', maxWidth: 220, fontFamily: 'monospace', fontSize: 11 }}>
                          {row.evidence_reference ? (
                            row.evidence_reference.startsWith('http') ? (
                              <a
                                href={row.evidence_reference}
                                target="_blank"
                                rel="noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                style={{ color: '#34D399', display: 'inline-flex', alignItems: 'center', gap: 4 }}
                              >
                                {row.evidence_reference.slice(0, 32)}... <ExternalLink size={11} />
                              </a>
                            ) : (
                              <span style={{ color: '#34D399' }}>{row.evidence_reference}</span>
                            )
                          ) : (
                            <span style={{ color: '#6B7280' }}>— none —</span>
                          )}
                        </td>
                        <td style={{ padding: '12px 8px' }}>
                          <span style={{ fontSize: 11, fontWeight: 700, padding: '3px 8px', borderRadius: 999, background: st.bg, color: st.color }}>
                            {st.label}
                          </span>
                        </td>
                        <td style={{ padding: '12px 8px', fontWeight: 700 }}>{row.credits_consumed}</td>
                        <td style={{ padding: '12px 8px', fontWeight: 700 }}>{fmtUSD(row.billable_amount_cents)}</td>
                        <td style={{ padding: '12px 8px', fontSize: 11, fontWeight: 600, color: sy.color }}>{sy.label}</td>
                      </tr>
                      {isOpen && (
                        <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                          <td colSpan={8} style={{ padding: '14px 20px', fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
                              <div><strong>Execution ID:</strong> <code>{row.id}</code></div>
                              <div><strong>Timestamp:</strong> {new Date(row.executed_at).toLocaleString()}</div>
                              <div><strong>Meter Event:</strong> <code>{row.stripe_meter_event_name}</code></div>
                              <div><strong>Idempotency Key:</strong> <code>{row.idempotency_key}</code></div>
                              <div style={{ gridColumn: '1 / -1' }}><strong>Verification Reason:</strong> {row.verification_reason}</div>
                              {row.stripe_sync_error && (
                                <div style={{ gridColumn: '1 / -1', color: '#F87171' }}>
                                  <strong>Stripe Sync Error:</strong> {row.stripe_sync_error}
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default BillingScreen;
