import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  DollarSign, TrendingUp, Send, MailCheck, Users, MousePointerClick,
  CalendarCheck, Shield, ShieldCheck, ShieldAlert, AlertTriangle,
  ChevronDown, ChevronRight, Loader2, Eye, Zap, Clock, CheckCircle2,
  XCircle, BarChart3, Target, Rocket, ArrowRight, Sparkles, Info
} from 'lucide-react';
import { useAuth } from '../AuthContext';

// ============================================================================
// TYPES
// ============================================================================

interface CampaignData {
  id: string;
  name: string;
  goal: string;
  tone: string;
  status: string;
  confidence_level?: string;
  confidence_reasons?: string[];
  pipeline_value?: number;
  total_batches?: number;
  total_drafts?: number;
  drafts_sent?: number;
  drafts_scheduled?: number;
  total_clicks?: number;
  created_at?: string;
}

interface RevenueStats {
  total_sent: number;
  total_scheduled: number;
  total_pending: number;
  total_clicks: number;
  total_replied: number;
  total_meetings: number;
  total_pipeline_value: number;
}

interface StageDistribution {
  [stage: string]: number;
}

const API_BASE = `http://${window.location.hostname}:8000/api/v1/outreach`;

// ============================================================================
// CONFIDENCE BADGE
// ============================================================================

function ConfidenceBadge({ level }: { level?: string }) {
  const configs: Record<string, { color: string; bg: string; icon: React.ReactNode; label: string }> = {
    high: {
      color: '#10B981', bg: 'rgba(16,185,129,0.1)',
      icon: <ShieldCheck size={14} />, label: 'High Confidence'
    },
    medium: {
      color: '#F59E0B', bg: 'rgba(245,158,11,0.1)',
      icon: <Shield size={14} />, label: 'Medium Confidence'
    },
    low: {
      color: '#EF4444', bg: 'rgba(239,68,68,0.1)',
      icon: <ShieldAlert size={14} />, label: 'Low Confidence'
    },
    pending: {
      color: '#6B7280', bg: 'rgba(107,114,128,0.1)',
      icon: <Clock size={14} />, label: 'Pending'
    },
  };
  const cfg = configs[level || 'pending'] || configs.pending;
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 6,
      padding: '4px 12px', borderRadius: 99, fontSize: 12, fontWeight: 600,
      color: cfg.color, background: cfg.bg, border: `1px solid ${cfg.color}22`,
    }}>
      {cfg.icon} {cfg.label}
    </span>
  );
}

// ============================================================================
// PIPELINE STAGES VISUALIZATION
// ============================================================================

const STAGES = [
  { key: 'Cold', label: 'Cold', color: '#6B7280', icon: <Users size={14} /> },
  { key: 'Contacted', label: 'Contacted', color: '#3B82F6', icon: <Send size={14} /> },
  { key: 'Replied', label: 'Replied', color: '#8B5CF6', icon: <MailCheck size={14} /> },
  { key: 'Meeting Booked', label: 'Meeting', color: '#10B981', icon: <CalendarCheck size={14} /> },
];

function PipelineFunnel({ distribution }: { distribution: StageDistribution }) {
  const total = Object.values(distribution).reduce((a, b) => a + b, 0) || 1;

  return (
    <div style={{ display: 'flex', gap: 4, alignItems: 'flex-end', height: 60 }}>
      {STAGES.map((stage, i) => {
        const count = distribution[stage.key] || 0;
        const height = Math.max(8, (count / total) * 60);
        return (
          <div key={stage.key} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, flex: 1 }}>
            <span style={{ fontSize: 11, fontWeight: 700, color: stage.color }}>{count}</span>
            <motion.div
              initial={{ height: 0 }}
              animate={{ height }}
              transition={{ delay: i * 0.1, duration: 0.5 }}
              style={{
                width: '100%', borderRadius: 4,
                background: `linear-gradient(180deg, ${stage.color}40, ${stage.color}20)`,
                border: `1px solid ${stage.color}30`,
              }}
            />
            <span style={{ fontSize: 10, color: 'hsl(var(--muted-foreground))', textAlign: 'center', lineHeight: 1.2 }}>
              {stage.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// ============================================================================
// MAIN COMPONENT
// ============================================================================

const RevenueDashboard: React.FC = () => {
  const { user } = useAuth();
  const userId = user?.id || '';

  const [campaigns, setCampaigns] = useState<CampaignData[]>([]);
  const [stats, setStats] = useState<RevenueStats>({
    total_sent: 0, total_scheduled: 0, total_pending: 0,
    total_clicks: 0, total_replied: 0, total_meetings: 0, total_pipeline_value: 0,
  });
  const [stageDistribution, setStageDistribution] = useState<StageDistribution>({});
  const [loading, setLoading] = useState(true);
  const [expandedCampaign, setExpandedCampaign] = useState<string | null>(null);
  const [simulatingDraft, setSimulatingDraft] = useState<string | null>(null);

  useEffect(() => {
    if (userId) loadDashboard();
  }, [userId]);

  const loadDashboard = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/revenue/dashboard/${userId}`);
      const data = await res.json();
      setCampaigns(data.campaigns || []);
      setStats(data.stats || stats);
      setStageDistribution(data.stage_distribution || {});
    } catch (e) {
      console.error('Failed to load revenue dashboard:', e);
    }
    setLoading(false);
  };

  const simulateClick = async (draftId: string) => {
    setSimulatingDraft(draftId);
    try {
      await fetch(`${API_BASE}/simulate/click`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, draft_id: draftId }),
      });
      await loadDashboard();
    } catch (e) { console.error('Simulate click failed:', e); }
    setSimulatingDraft(null);
  };

  const simulateReply = async (draftId: string) => {
    setSimulatingDraft(draftId);
    try {
      await fetch(`${API_BASE}/simulate/reply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, draft_id: draftId }),
      });
      await loadDashboard();
    } catch (e) { console.error('Simulate reply failed:', e); }
    setSimulatingDraft(null);
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 80, gap: 12 }}>
        <Loader2 size={20} className="fos-spin" color="#6366F1" />
        <span style={{ color: 'hsl(var(--muted-foreground))' }}>Loading revenue data...</span>
      </div>
    );
  }

  const hasCampaigns = campaigns.length > 0;
  const hasActivity = stats.total_sent > 0 || stats.total_pending > 0;

  return (
    <div>
      {/* ═══ KPI STRIP ═══ */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 16, marginBottom: 32 }}>
        {/* Pipeline Value */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0 }}
          className="shadcn-card"
          style={{
            padding: '20px 24px',
            background: 'linear-gradient(135deg, rgba(16,185,129,0.05), transparent)',
            borderColor: 'rgba(16,185,129,0.15)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{
              width: 40, height: 40, borderRadius: 10,
              background: 'rgba(16,185,129,0.1)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <DollarSign size={18} color="#10B981" />
            </div>
            <div>
              <div style={{ fontSize: 24, fontWeight: 700, lineHeight: 1, color: '#10B981' }}>
                ${(stats.total_pipeline_value || 0).toLocaleString()}
              </div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 500, marginTop: 3 }}>
                Pipeline Value
              </div>
            </div>
          </div>
        </motion.div>

        {/* Emails Sent */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.05 }}
          className="shadcn-card"
          style={{ padding: '20px 24px' }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{
              width: 40, height: 40, borderRadius: 10,
              background: 'rgba(59,130,246,0.1)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <Send size={18} color="#3B82F6" />
            </div>
            <div>
              <div style={{ fontSize: 24, fontWeight: 700, lineHeight: 1 }}>{stats.total_sent}</div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 500, marginTop: 3 }}>
                Emails Sent
              </div>
            </div>
          </div>
        </motion.div>

        {/* Replies */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1 }}
          className="shadcn-card"
          style={{
            padding: '20px 24px',
            background: stats.total_replied > 0
              ? 'linear-gradient(135deg, rgba(139,92,246,0.05), transparent)' : undefined,
            borderColor: stats.total_replied > 0 ? 'rgba(139,92,246,0.15)' : undefined,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{
              width: 40, height: 40, borderRadius: 10,
              background: 'rgba(139,92,246,0.1)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <MailCheck size={18} color="#8B5CF6" />
            </div>
            <div>
              <div style={{ fontSize: 24, fontWeight: 700, lineHeight: 1 }}>{stats.total_replied}</div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 500, marginTop: 3 }}>
                Replies
              </div>
            </div>
          </div>
        </motion.div>

        {/* Meetings */}
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.15 }}
          className="shadcn-card"
          style={{
            padding: '20px 24px',
            background: stats.total_meetings > 0
              ? 'linear-gradient(135deg, rgba(16,185,129,0.08), transparent)' : undefined,
            borderColor: stats.total_meetings > 0 ? 'rgba(16,185,129,0.2)' : undefined,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{
              width: 40, height: 40, borderRadius: 10,
              background: 'rgba(16,185,129,0.1)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <CalendarCheck size={18} color="#10B981" />
            </div>
            <div>
              <div style={{ fontSize: 24, fontWeight: 700, lineHeight: 1 }}>{stats.total_meetings}</div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', fontWeight: 500, marginTop: 3 }}>
                Meetings Booked
              </div>
            </div>
          </div>
        </motion.div>
      </div>

      {/* ═══ PROSPECT PIPELINE ═══ */}
      {Object.keys(stageDistribution).length > 0 && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="shadcn-card"
          style={{ padding: 24, marginBottom: 32 }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <TrendingUp size={16} color="#8B5CF6" />
              <h3 style={{ fontSize: 16, fontWeight: 700, margin: 0 }}>Prospect Pipeline</h3>
            </div>
            <span style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>
              {Object.values(stageDistribution).reduce((a, b) => a + b, 0)} total prospects
            </span>
          </div>
          <PipelineFunnel distribution={stageDistribution} />
        </motion.div>
      )}

      {/* ═══ CAMPAIGNS LIST ═══ */}
      <div style={{ marginBottom: 16, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <h3 style={{
          fontSize: 20, fontWeight: 700, letterSpacing: '-0.01em',
          fontFamily: "'Plus Jakarta Sans', sans-serif", margin: 0,
        }}>
          Campaigns
        </h3>
        {hasCampaigns && (
          <span style={{ fontSize: 13, color: 'hsl(var(--muted-foreground))' }}>
            {campaigns.length} campaign{campaigns.length > 1 ? 's' : ''}
          </span>
        )}
      </div>

      {!hasCampaigns ? (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="shadcn-card"
          style={{
            padding: '60px 32px', textAlign: 'center',
            background: 'linear-gradient(135deg, rgba(20,20,22,0.6) 0%, rgba(9,9,11,0.8) 100%)',
          }}
        >
          <div style={{
            width: 56, height: 56, borderRadius: 14, margin: '0 auto 20px',
            background: 'linear-gradient(135deg, rgba(99,102,241,0.1), rgba(139,92,246,0.1))',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <Rocket size={24} color="#6366F1" />
          </div>
          <h3 style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>No campaigns yet</h3>
          <p style={{ fontSize: 14, color: 'hsl(var(--muted-foreground))', maxWidth: 400, margin: '0 auto', lineHeight: 1.6 }}>
            Use the Outreach tab to generate emails. Each batch becomes a campaign
            with confidence scoring, safety audits, and pipeline tracking.
          </p>
        </motion.div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {campaigns.map((campaign, i) => (
            <motion.div
              key={campaign.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.05 }}
              className="shadcn-card"
              style={{
                padding: 0, overflow: 'hidden',
                borderColor: expandedCampaign === campaign.id ? 'rgba(99,102,241,0.3)' : undefined,
                transition: 'border-color 200ms',
              }}
            >
              {/* Campaign Header */}
              <button
                onClick={() => setExpandedCampaign(expandedCampaign === campaign.id ? null : campaign.id)}
                style={{
                  width: '100%', border: 'none', background: 'transparent',
                  padding: '20px 24px', cursor: 'pointer', textAlign: 'left',
                  display: 'flex', alignItems: 'center', gap: 16,
                }}
              >
                <div style={{ flex: 1 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
                    <h4 style={{ fontSize: 15, fontWeight: 700, margin: 0, color: 'hsl(var(--foreground))' }}>
                      {campaign.name}
                    </h4>
                    <ConfidenceBadge level={campaign.confidence_level} />
                    {campaign.status === 'launched' && (
                      <span style={{
                        padding: '3px 10px', borderRadius: 99, fontSize: 11, fontWeight: 600,
                        color: '#3B82F6', background: 'rgba(59,130,246,0.1)',
                      }}>
                        ● Live
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: 13, color: 'hsl(var(--muted-foreground))' }}>{campaign.goal}</div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
                  {/* Pipeline Value */}
                  {(campaign.pipeline_value || 0) > 0 && (
                    <div style={{ textAlign: 'right' }}>
                      <div style={{ fontSize: 16, fontWeight: 700, color: '#10B981' }}>
                        ${(campaign.pipeline_value || 0).toLocaleString()}
                      </div>
                      <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>pipeline</div>
                    </div>
                  )}

                  {/* Draft stats */}
                  <div style={{ display: 'flex', gap: 16 }}>
                    <div style={{ textAlign: 'center' }}>
                      <div style={{ fontSize: 16, fontWeight: 700 }}>{campaign.total_drafts || 0}</div>
                      <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>drafts</div>
                    </div>
                    <div style={{ textAlign: 'center' }}>
                      <div style={{ fontSize: 16, fontWeight: 700, color: '#3B82F6' }}>{campaign.drafts_sent || 0}</div>
                      <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>sent</div>
                    </div>
                    <div style={{ textAlign: 'center' }}>
                      <div style={{ fontSize: 16, fontWeight: 700, color: '#F59E0B' }}>{campaign.total_clicks || 0}</div>
                      <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>clicks</div>
                    </div>
                  </div>

                  {expandedCampaign === campaign.id ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                </div>
              </button>

              {/* Expanded Campaign Detail */}
              <AnimatePresence>
                {expandedCampaign === campaign.id && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.2 }}
                    style={{ overflow: 'hidden' }}
                  >
                    <div style={{ padding: '0 24px 24px', borderTop: '1px solid var(--border)' }}>
                      {/* Confidence Reasons */}
                      {campaign.confidence_reasons && campaign.confidence_reasons.length > 0 && (
                        <div style={{ marginTop: 20, marginBottom: 20 }}>
                          <div style={{
                            display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12,
                            fontSize: 13, fontWeight: 600, color: 'hsl(var(--foreground))',
                          }}>
                            <Target size={14} color="#8B5CF6" />
                            Campaign Confidence
                          </div>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                            {campaign.confidence_reasons.map((reason, ri) => (
                              <div key={ri} style={{
                                fontSize: 13, color: 'hsl(var(--muted-foreground))',
                                padding: '6px 12px', borderRadius: 8,
                                background: 'rgba(255,255,255,0.02)',
                                border: '1px solid rgba(255,255,255,0.04)',
                              }}>
                                {reason}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Quick Actions */}
                      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                        <div style={{
                          display: 'flex', alignItems: 'center', gap: 8,
                          padding: '8px 14px', borderRadius: 8, fontSize: 13,
                          background: 'rgba(99,102,241,0.06)', border: '1px solid rgba(99,102,241,0.15)',
                          color: '#818CF8',
                        }}>
                          <BarChart3 size={14} />
                          Tone: {campaign.tone || 'professional'}
                        </div>
                        {campaign.total_batches && campaign.total_batches > 0 && (
                          <div style={{
                            display: 'flex', alignItems: 'center', gap: 8,
                            padding: '8px 14px', borderRadius: 8, fontSize: 13,
                            background: 'rgba(245,158,11,0.06)', border: '1px solid rgba(245,158,11,0.15)',
                            color: '#FBBF24',
                          }}>
                            <Users size={14} />
                            {campaign.total_batches} batch{campaign.total_batches > 1 ? 'es' : ''}
                          </div>
                        )}
                      </div>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </motion.div>
          ))}
        </div>
      )}

      {/* ═══ CLICK TRACKING STATS ═══ */}
      {stats.total_clicks > 0 && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="shadcn-card"
          style={{ padding: 24, marginTop: 32 }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
            <MousePointerClick size={16} color="#F59E0B" />
            <h3 style={{ fontSize: 16, fontWeight: 700, margin: 0 }}>Engagement Signals</h3>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 16 }}>
            <div style={{ padding: 16, borderRadius: 10, background: 'rgba(245,158,11,0.04)', border: '1px solid rgba(245,158,11,0.1)' }}>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#F59E0B' }}>{stats.total_clicks}</div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>Total Link Clicks</div>
            </div>
            <div style={{ padding: 16, borderRadius: 10, background: 'rgba(139,92,246,0.04)', border: '1px solid rgba(139,92,246,0.1)' }}>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#8B5CF6' }}>{stats.total_replied}</div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>Replies Received</div>
            </div>
            <div style={{ padding: 16, borderRadius: 10, background: 'rgba(59,130,246,0.04)', border: '1px solid rgba(59,130,246,0.1)' }}>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#3B82F6' }}>
                {stats.total_sent > 0 ? ((stats.total_replied / stats.total_sent) * 100).toFixed(1) : '0'}%
              </div>
              <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))' }}>Reply Rate</div>
            </div>
          </div>
        </motion.div>
      )}
    </div>
  );
};

export default RevenueDashboard;
