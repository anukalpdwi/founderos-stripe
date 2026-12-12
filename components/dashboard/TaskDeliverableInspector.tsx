import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  CheckCircle2, AlertCircle, Clock, ShieldCheck, Mail, Send,
  Edit3, RotateCw, XCircle, ChevronDown, ChevronUp, ExternalLink,
  Sparkles, Check, Save, Copy
} from 'lucide-react';
import type { PersistentTask } from '../../types';

interface TaskDeliverableInspectorProps {
  task: PersistentTask;
  onRefresh: () => void;
  onClose?: () => void;
}

export const TaskDeliverableInspector: React.FC<TaskDeliverableInspectorProps> = ({
  task,
  onRefresh,
  onClose,
}) => {
  const deliverable = task.deliverable || {};
  const draft = deliverable.email_draft || deliverable.outreach_draft || { subject: '', body: '' };
  const critique = deliverable.critique;
  const grounding = deliverable.grounding;
  const research = deliverable.prospect_research;
  const followups = deliverable.followups || [];

  const initialRecipient = deliverable.target?.recipient_email || deliverable.recipient_email || '';
  const [isEditing, setIsEditing] = useState(false);
  const [recipientEmail, setRecipientEmail] = useState(initialRecipient);
  const [subject, setSubject] = useState(draft.subject || '');
  const [body, setBody] = useState(draft.body || '');
  const [isSaving, setIsSaving] = useState(false);
  const [isApproving, setIsApproving] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [reviseInstruction, setReviseInstruction] = useState('');
  const [isRevising, setIsRevising] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const [declinedEmail, setDeclinedEmail] = useState(false);
  const [showAddEmailInput, setShowAddEmailInput] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [showSources, setShowSources] = useState(false);
  const [showFollowups, setShowFollowups] = useState(false);
  const [serverFollowups, setServerFollowups] = useState<any[]>([]);
  const [nextAction, setNextAction] = useState<any>(null);

  useEffect(() => {
    let isMounted = true;
    const fetchFollowups = async () => {
      if (!task.id) return;
      try {
        const res = await fetch(`/api/v1/tasks/${task.id}/followups`);
        if (res.ok) {
          const data = await res.json();
          if (isMounted) {
            setServerFollowups(data.followups || []);
            setNextAction(data.next_action || null);
          }
        }
      } catch (err) {
        console.warn('Could not fetch server follow-ups:', err);
      }
    };

    fetchFollowups();
    return () => { isMounted = false; };
  }, [task.id, task.status]);

  useEffect(() => {
    if (!isEditing) {
      const activeSub = draft.subject || deliverable.outreach_draft?.subject || '';
      const activeBod = draft.body || deliverable.outreach_draft?.body || '';
      const currentRecipient = deliverable.target?.recipient_email || deliverable.recipient_email || '';
      setSubject(activeSub);
      setBody(activeBod);
      setRecipientEmail(currentRecipient);
    }
  }, [draft.subject, draft.body, deliverable.outreach_draft?.subject, deliverable.outreach_draft?.body, deliverable.target?.recipient_email, deliverable.recipient_email, isEditing]);

  const activeChannel = (deliverable.channel || 'email').toLowerCase();
  const channelsMap: Record<string, any> = deliverable.channels || {};
  const versionHistory: any[] = deliverable.version_history || [];
  const channelDraftBody =
    activeChannel !== 'email' && deliverable.channel_draft?.body
      ? deliverable.channel_draft.body
      : '';

  const activeSubject = isEditing ? subject : (subject || draft.subject || deliverable.outreach_draft?.subject || '');
  const activeBody = isEditing ? body : (body || channelDraftBody || draft.body || deliverable.outreach_draft?.body || '');
  const activeRecipient = isEditing ? recipientEmail : (recipientEmail || deliverable.target?.recipient_email || deliverable.recipient_email || '');

  const handleReviseWithJarvis = async () => {
    if (!reviseInstruction.trim() || isRevising) return;
    setIsRevising(true);
    setActionError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/revise`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ instruction: reviseInstruction.trim(), channel: activeChannel }),
      });
      if (res.ok) {
        setReviseInstruction('');
        onRefresh();
      } else {
        const err = await res.json().catch(() => ({}));
        setActionError(err.detail || 'Failed to revise deliverable');
      }
    } catch (e: any) {
      setActionError(e?.message || 'Revision request failed');
    } finally {
      setIsRevising(false);
    }
  };

  const handleSwitchChannel = async (newChannel: string) => {
    setActionError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/deliverable`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel: newChannel }),
      });
      if (res.ok) onRefresh();
    } catch (e: any) {
      setActionError(e?.message || 'Failed to switch channel');
    }
  };

  const handleSaveEdits = async () => {
    setIsSaving(true);
    setActionError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/deliverable`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subject, body, recipient_email: recipientEmail }),
      });
      if (res.ok) {
        setIsEditing(false);
        onRefresh();
      } else {
        const err = await res.json().catch(() => ({}));
        setActionError(err.detail || 'Failed to save deliverable edits');
      }
    } catch (e: any) {
      console.error('Failed to save deliverable', e);
      setActionError(e?.message || 'Failed to save deliverable');
    } finally {
      setIsSaving(false);
    }
  };

  const handleApprove = async () => {
    setIsApproving(true);
    setActionError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: task.user_id,
          expected_action_hash: deliverable.action_hash || undefined,
        }),
      });
      if (res.ok) {
        onRefresh();
      } else {
        const err = await res.json().catch(() => ({}));
        setActionError(err.detail || 'Failed to approve outreach action');
      }
    } catch (e: any) {
      console.error('Failed to approve ATXP action', e);
      setActionError(e?.message || 'Network error during approval');
    } finally {
      setIsApproving(false);
    }
  };

  const handleCancel = async () => {
    setIsCancelling(true);
    setActionError(null);
    try {
      await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/cancel`, { method: 'POST' });
      onRefresh();
    } catch (e: any) {
      console.error('Failed to cancel task', e);
      setActionError(e?.message || 'Failed to cancel task');
    } finally {
      setIsCancelling(false);
    }
  };

  const handleRetry = async () => {
    setIsRetrying(true);
    setActionError(null);
    try {
      await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/retry`, { method: 'POST' });
      onRefresh();
    } catch (e: any) {
      console.error('Failed to retry task', e);
      setActionError(e?.message || 'Failed to retry task');
    } finally {
      setIsRetrying(false);
    }
  };

  const handleDiscoverContact = async () => {
    setIsDiscovering(true);
    setActionError(null);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/discover-contact`, {
        method: 'POST',
      });
      if (res.ok) {
        onRefresh();
      } else {
        const err = await res.json().catch(() => ({}));
        setActionError(err.detail || 'Contact discovery failed');
      }
    } catch (e: any) {
      console.error('Failed to discover contact', e);
      setActionError(e?.message || 'Contact discovery request failed');
    } finally {
      setIsDiscovering(false);
    }
  };

  const copyToClipboard = () => {
    navigator.clipboard.writeText(`Subject: ${activeSubject}\n\n${activeBody}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const deliverableType = deliverable.type || (activeBody ? 'email_outreach' : 'unknown');
  const isQualityRejected = Boolean(deliverable.quality_blocked || critique?.verdict === 'rejected');

  // Status badge colors
  const statusBadge = () => {
    switch (task.status) {
      case 'completed':
        return { text: 'Completed', bg: 'rgba(16,185,129,0.15)', color: '#10B981', border: 'rgba(16,185,129,0.3)' };
      case 'waiting_for_approval':
        return { text: 'Awaiting Founder Approval', bg: 'rgba(139,92,246,0.15)', color: '#A78BFA', border: 'rgba(139,92,246,0.3)' };
      case 'running':
        return { text: 'Running', bg: 'rgba(59,130,246,0.15)', color: '#60A5FA', border: 'rgba(59,130,246,0.3)' };
      case 'failed':
        return { text: 'Failed', bg: 'rgba(239,68,68,0.15)', color: '#F87171', border: 'rgba(239,68,68,0.3)' };
      case 'cancelled':
        return { text: 'Cancelled', bg: 'rgba(107,114,128,0.15)', color: '#9CA3AF', border: 'rgba(107,114,128,0.3)' };
      default:
        return { text: 'Queued', bg: 'rgba(255,255,255,0.08)', color: '#D1D5DB', border: 'rgba(255,255,255,0.15)' };
    }
  };

  const badge = statusBadge();

  return (
    <div style={{
      background: 'rgba(20,20,25,0.95)',
      border: '1px solid rgba(255,255,255,0.08)',
      borderRadius: 16,
      padding: 24,
      backdropFilter: 'blur(24px)',
      boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
      color: '#FFFFFF',
      maxWidth: 820,
      width: '100%',
      margin: '0 auto',
    }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
            <span style={{
              display: 'inline-flex', alignItems: 'center', gap: 6,
              padding: '4px 10px', borderRadius: 99, fontSize: 12, fontWeight: 600,
              background: badge.bg, color: badge.color, border: `1px solid ${badge.border}`
            }}>
              {task.status === 'running' && <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'currentColor', animation: 'pulse 1.5s infinite' }} />}
              {badge.text}
            </span>
            <span style={{ fontSize: 12, color: 'rgba(255,255,255,0.4)', fontFamily: 'monospace' }}>
              {task.id}
            </span>
          </div>
          <h3 style={{ fontSize: 18, fontWeight: 700, margin: 0 }}>{task.goal}</h3>
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          {task.status === 'running' && (
            <button
              onClick={handleCancel}
              disabled={isCancelling}
              style={{
                display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px',
                borderRadius: 8, background: 'rgba(239,68,68,0.15)', border: '1px solid rgba(239,68,68,0.3)',
                color: '#F87171', fontSize: 12, fontWeight: 600, cursor: 'pointer'
              }}
            >
              <XCircle size={14} /> Cancel
            </button>
          )}

          {(task.status === 'failed' || task.status === 'cancelled') && (
            <button
              onClick={handleRetry}
              disabled={isRetrying}
              style={{
                display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px',
                borderRadius: 8, background: 'rgba(139,92,246,0.15)', border: '1px solid rgba(139,92,246,0.3)',
                color: '#A78BFA', fontSize: 12, fontWeight: 600, cursor: 'pointer'
              }}
            >
              <RotateCw size={14} /> Retry
            </button>
          )}

          {onClose && (
            <button
              onClick={onClose}
              style={{
                background: 'transparent', border: 'none', color: 'rgba(255,255,255,0.5)',
                cursor: 'pointer', fontSize: 16, padding: '4px 8px'
              }}
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {task.error_message && (
        <div style={{
          marginBottom: 20,
          padding: '12px 16px',
          borderRadius: 10,
          background: 'rgba(239,68,68,0.12)',
          border: '1px solid rgba(239,68,68,0.25)',
          color: '#FCA5A5',
          fontSize: 13,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
        }}>
          <AlertCircle size={18} color="#F87171" style={{ flexShrink: 0 }} />
          <div>
            <div style={{ fontWeight: 600, color: '#F87171', marginBottom: 2 }}>
              {task.status === 'failed' ? 'Mission Failed' : 'System Alert'}
            </div>
            <div>{task.error_message}</div>
          </div>
        </div>
      )}

      {/* Execution Stepper History */}
      {task.steps && task.steps.length > 0 && (
        <div style={{
          background: 'rgba(255,255,255,0.02)', border: '1px solid rgba(255,255,255,0.05)',
          borderRadius: 12, padding: 14, marginBottom: 20
        }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: 'rgba(255,255,255,0.5)', marginBottom: 8, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            Verified Pipeline Execution
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {task.steps.map((st) => (
              <div key={st.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  {st.status === 'completed' ? (
                    <CheckCircle2 size={15} color="#10B981" />
                  ) : st.status === 'running' ? (
                    <span style={{ width: 14, height: 14, borderRadius: '50%', border: '2px solid #8B5CF6', borderTopColor: 'transparent', animation: 'spin 1s linear infinite' }} />
                  ) : (
                    <Clock size={15} color="rgba(255,255,255,0.3)" />
                  )}
                  <span style={{ color: st.status === 'completed' ? '#FFFFFF' : 'rgba(255,255,255,0.6)', fontWeight: 500 }}>
                    Step {st.step_number}: {st.step_name}
                  </span>
                </div>
                <div style={{ display: 'flex', gap: 12, color: 'rgba(255,255,255,0.4)', fontSize: 12 }}>
                  {st.output_summary && <span style={{ color: '#A78BFA' }}>{st.output_summary}</span>}
                  {st.duration_sec > 0 && <span>{st.duration_sec}s</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Action Error Alert */}
      {actionError && (
        <div style={{
          background: 'rgba(239,68,68,0.15)', border: '1px solid rgba(239,68,68,0.4)',
          borderRadius: 8, padding: '10px 14px', marginBottom: 16, color: '#FCA5A5', fontSize: 13
        }}>
          <div style={{ fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
            <AlertCircle size={15} color="#F87171" /> Action Failed
          </div>
          <div style={{ marginTop: 4 }}>{actionError}</div>
        </div>
      )}

      {/* Blocker / Adaptive Email-or-Alternative Prompt */}
      {(isQualityRejected || deliverable.is_blocked || (deliverableType === 'email_outreach' && !activeRecipient && task.status === 'waiting_for_approval')) && (
        <div style={{
          background: isQualityRejected || deliverable.is_blocked ? 'rgba(239, 68, 68, 0.12)' : 'rgba(139, 92, 246, 0.12)',
          border: `1px solid ${isQualityRejected || deliverable.is_blocked ? 'rgba(239, 68, 68, 0.35)' : 'rgba(139, 92, 246, 0.35)'}`,
          borderRadius: 12,
          padding: '14px 16px',
          marginBottom: 16,
          display: 'flex',
          flexDirection: 'column',
          gap: 12
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
            <AlertCircle size={18} color={isQualityRejected || deliverable.is_blocked ? '#F87171' : '#A78BFA'} style={{ marginTop: 2, flexShrink: 0 }} />
            <div style={{ fontSize: 13, lineHeight: 1.5, color: isQualityRejected || deliverable.is_blocked ? '#FECACA' : '#DDD6FE', flex: 1 }}>
              <div style={{ fontWeight: 700, color: isQualityRejected || deliverable.is_blocked ? '#F87171' : '#FFFFFF', marginBottom: 2 }}>
                {isQualityRejected
                  ? 'Blocked by Quality Gate — Approval Disabled'
                  : !declinedEmail
                  ? `No verified email found for ${deliverable.target?.person || 'this prospect'}. Do you have their email?`
                  : activeChannel !== 'email'
                  ? `Switched to ${activeChannel.toUpperCase()} — Ready to Outreach`
                  : 'Outreach Blocked — Verified Recipient Missing'}
              </div>
              <div style={{ color: 'rgba(255,255,255,0.75)' }}>
                {isQualityRejected
                  ? (deliverable.blocker_reason || 'This draft failed the Quality Gate and cannot be approved until revised or retried.')
                  : !declinedEmail
                  ? `I researched ${deliverable.target?.company || 'their company'} and prepared your outreach. Add their email to send automatically, or click No to use ${Object.entries(channelsMap).filter(([k, v]: [string, any]) => k !== 'email' && v?.available).map(([k]) => k.toUpperCase()).join(' / ') || 'an alternative channel'}.`
                  : (deliverable.blocker_reason || 'Recommended alternative channel and tailored message are ready below.')}
              </div>
            </div>
          </div>

          {isQualityRejected && (
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingLeft: 30 }}>
              <button
                type="button"
                disabled={isRevising}
                onClick={async () => {
                  setIsRevising(true);
                  setActionError(null);
                  try {
                    const res = await fetch(`http://localhost:8000/api/v1/tasks/${task.id}/revise`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                        instruction: 'Fix all Quality Gate issues: remove any unverified funding/facts, personalize for the prospect, and ensure zero placeholders.',
                        channel: activeChannel,
                      }),
                    });
                    if (res.ok) onRefresh();
                    else {
                      const err = await res.json().catch(() => ({}));
                      setActionError(err.detail || 'Auto-fix failed');
                    }
                  } finally {
                    setIsRevising(false);
                  }
                }}
                style={{
                  padding: '6px 14px', borderRadius: 8, fontSize: 12, fontWeight: 600,
                  cursor: isRevising ? 'wait' : 'pointer',
                  background: '#8B5CF6', border: 'none', color: '#FFFFFF'
                }}
              >
                <Sparkles size={12} style={{ display: 'inline', marginRight: 5 }} />
                {isRevising ? 'Fixing with Jarvis...' : 'Auto-Fix with Jarvis'}
              </button>
              <button
                type="button"
                onClick={() => setIsEditing(true)}
                style={{
                  padding: '6px 12px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: 'pointer',
                  background: 'rgba(255,255,255,0.08)', border: '1px solid rgba(255,255,255,0.14)', color: '#FFFFFF'
                }}
              >
                Edit Manually
              </button>
            </div>
          )}

          {!activeRecipient && activeChannel === 'email' && !deliverable.execution_result && !declinedEmail && (
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingLeft: 30 }}>
              <span style={{ fontSize: 12, color: 'rgba(255,255,255,0.75)', marginRight: 4 }}>
                Do you have {deliverable.target?.person || 'their'} email?
              </span>
              <button
                type="button"
                onClick={() => { setShowAddEmailInput(true); setIsEditing(true); }}
                style={{
                  padding: '6px 14px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: 'pointer',
                  background: '#FFFFFF', border: 'none', color: '#09090B'
                }}
              >
                Yes, Add Email
              </button>
              <button
                type="button"
                onClick={() => {
                  setDeclinedEmail(true);
                  const firstAlt = Object.entries(channelsMap).find(([k, v]: [string, any]) => k !== 'email' && v?.available);
                  if (firstAlt && activeChannel === 'email') {
                    handleSwitchChannel(firstAlt[0]);
                  }
                }}
                style={{
                  padding: '6px 14px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: 'pointer',
                  background: 'rgba(139,92,246,0.2)', border: '1px solid rgba(139,92,246,0.4)', color: '#DDD6FE'
                }}
              >
                No — Suggest Alternative Channel
              </button>
              <button
                type="button"
                onClick={handleDiscoverContact}
                disabled={isDiscovering}
                style={{
                  padding: '6px 12px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: isDiscovering ? 'wait' : 'pointer',
                  background: 'rgba(255,255,255,0.06)', border: '1px solid rgba(255,255,255,0.12)', color: 'rgba(255,255,255,0.8)'
                }}
              >
                {isDiscovering ? 'Scanning...' : 'Re-scan Channels'}
              </button>
            </div>
          )}

          {showAddEmailInput && isEditing && (
            <div style={{ display: 'flex', gap: 8, paddingLeft: 30 }}>
              <input
                type="email"
                placeholder="name@company.com"
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
                style={{
                  flex: 1, padding: '7px 12px', borderRadius: 8,
                  background: 'rgba(0,0,0,0.45)', border: '1px solid rgba(139,92,246,0.45)',
                  color: '#FFFFFF', fontSize: 13, outline: 'none'
                }}
              />
              <button
                type="button"
                onClick={async () => {
                  await handleSaveEdits();
                  setShowAddEmailInput(false);
                }}
                disabled={!recipientEmail.trim() || isSaving}
                style={{
                  padding: '7px 14px', borderRadius: 8, fontSize: 12, fontWeight: 600,
                  background: '#10B981', border: 'none', color: '#052E16', cursor: 'pointer'
                }}
              >
                {isSaving ? 'Saving...' : 'Save Email'}
              </button>
            </div>
          )}
        </div>
      )}

      {/* Omnichannel Availability Strip */}
      {deliverableType === 'email_outreach' && Object.keys(channelsMap).length > 0 && (
        <div style={{
          display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8,
          marginBottom: 16, padding: '10px 14px', borderRadius: 10,
          background: 'rgba(255,255,255,0.02)', border: '1px solid rgba(255,255,255,0.06)'
        }}>
          <span style={{ fontSize: 11, fontWeight: 600, color: 'rgba(255,255,255,0.45)', textTransform: 'uppercase', letterSpacing: '0.06em', marginRight: 4 }}>
            Channels:
          </span>
          {Object.entries(channelsMap).map(([chKey, chVal]: [string, any]) => {
            const avail = Boolean(chVal?.available);
            const isSelected = activeChannel === chKey;
            return (
              <button
                key={chKey}
                type="button"
                disabled={!avail}
                onClick={() => avail && handleSwitchChannel(chKey)}
                title={avail ? chVal?.value : (chVal?.reason || 'Not found')}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6,
                  padding: '4px 10px', borderRadius: 99, fontSize: 12, fontWeight: 600,
                  cursor: avail ? 'pointer' : 'not-allowed',
                  background: isSelected ? 'rgba(139,92,246,0.22)' : avail ? 'rgba(16,185,129,0.1)' : 'rgba(255,255,255,0.03)',
                  border: `1px solid ${isSelected ? 'rgba(139,92,246,0.5)' : avail ? 'rgba(16,185,129,0.25)' : 'rgba(255,255,255,0.06)'}`,
                  color: isSelected ? '#DDD6FE' : avail ? '#34D399' : 'rgba(255,255,255,0.35)'
                }}
              >
                <span>{chKey.replace('_', ' ').toUpperCase()}</span>
                {avail && chVal?.value && chKey !== 'email' && (
                  <a
                    href={chVal.value}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    style={{ color: 'inherit', display: 'inline-flex' }}
                  >
                    <ExternalLink size={11} />
                  </a>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Typed Deliverable: Clarification */}
      {deliverableType === 'clarification' && (
        <div style={{
          background: 'rgba(139,92,246,0.08)', border: '1px solid rgba(139,92,246,0.28)',
          borderRadius: 14, padding: 20, marginBottom: 20
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 700, color: '#C4B5FD', marginBottom: 8 }}>
            <Sparkles size={15} /> Jarvis needs a quick detail
          </div>
          <div style={{ fontSize: 14, color: 'rgba(255,255,255,0.9)', lineHeight: 1.6 }}>
            {deliverable.question || 'Could you share a bit more detail so I can execute this accurately?'}
          </div>
          <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.55)', marginTop: 10 }}>
            Reply in the chat box below with the missing details and I will continue right away.
          </div>
        </div>
      )}

      {/* Typed Deliverable: Lead Discovery */}
      {deliverableType === 'lead_list' && (
        <div style={{
          background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 14, padding: 20, marginBottom: 20
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
            <span style={{ fontSize: 13, fontWeight: 600, color: '#34D399' }}>
              Deliverable: Discovered Leads ({Array.isArray(deliverable.leads) ? deliverable.leads.length : 0})
            </span>
          </div>
          {Array.isArray(deliverable.leads) && deliverable.leads.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {deliverable.leads.map((lead: any, idx: number) => (
                <div key={idx} style={{
                  padding: '12px 14px', borderRadius: 10,
                  background: 'rgba(0,0,0,0.35)', border: '1px solid rgba(255,255,255,0.07)'
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <div style={{ fontWeight: 700, fontSize: 14, color: '#FFFFFF' }}>
                      {lead.person_name || lead.name || 'Founder'} {lead.company_name ? `· ${lead.company_name}` : ''}
                    </div>
                    {lead.email && (
                      <span style={{ fontSize: 12, color: '#34D399', fontFamily: 'monospace' }}>{lead.email}</span>
                    )}
                  </div>
                  {(lead.role || lead.industry || lead.funding_stage) && (
                    <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.55)', marginTop: 4 }}>
                      {[lead.role, lead.industry, lead.funding_stage].filter(Boolean).join(' • ')}
                    </div>
                  )}
                  {lead.summary && (
                    <div style={{ fontSize: 12.5, color: 'rgba(255,255,255,0.75)', marginTop: 6, lineHeight: 1.5 }}>
                      {lead.summary}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 13.5, color: 'rgba(255,255,255,0.8)', lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>
              {deliverable.summary || 'No verified leads matched your criteria.'}
            </div>
          )}
        </div>
      )}

      {/* Typed Deliverable: Research Report */}
      {deliverableType === 'research_report' && (
        <div style={{
          background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 14, padding: 20, marginBottom: 20
        }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: '#60A5FA', marginBottom: 12 }}>
            Deliverable: Grounded Research Report
          </div>
          <div style={{ fontSize: 13.5, color: 'rgba(255,255,255,0.85)', lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>
            {deliverable.summary || 'Research complete.'}
          </div>
        </div>
      )}

      {/* Main Deliverable Card (Outreach Email) */}
      {deliverableType === 'email_outreach' && activeBody ? (
        <div style={{
          background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 14, padding: 20, marginBottom: 20
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Mail size={16} color="#8B5CF6" />
              <span style={{ fontSize: 13, fontWeight: 600, color: '#A78BFA' }}>
                Deliverable: Outreach Email
              </span>
            </div>

            <div style={{ display: 'flex', gap: 8 }}>
              {(!activeRecipient || deliverable.is_blocked) && !isEditing && (
                <button
                  onClick={handleDiscoverContact}
                  disabled={isDiscovering}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 5, padding: '4px 10px',
                    borderRadius: 6, background: 'rgba(59,130,246,0.15)', border: '1px solid rgba(59,130,246,0.3)',
                    color: '#60A5FA', fontSize: 12, fontWeight: 600, cursor: isDiscovering ? 'wait' : 'pointer'
                  }}
                >
                  <Sparkles size={13} className={isDiscovering ? 'animate-spin' : ''} />
                  {isDiscovering ? 'Discovering...' : 'Discover Contact'}
                </button>
              )}

              <button
                onClick={copyToClipboard}
                style={{
                  display: 'flex', alignItems: 'center', gap: 5, padding: '4px 10px',
                  borderRadius: 6, background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)',
                  color: 'rgba(255,255,255,0.7)', fontSize: 12, cursor: 'pointer'
                }}
              >
                {copied ? <Check size={13} color="#10B981" /> : <Copy size={13} />}
                {copied ? 'Copied' : 'Copy'}
              </button>

              {!isEditing ? (
                <button
                  onClick={() => setIsEditing(true)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 5, padding: '4px 10px',
                    borderRadius: 6, background: 'rgba(139,92,246,0.15)', border: '1px solid rgba(139,92,246,0.3)',
                    color: '#A78BFA', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                  }}
                >
                  <Edit3 size={13} /> Edit
                </button>
              ) : (
                <button
                  onClick={handleSaveEdits}
                  disabled={isSaving}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 5, padding: '4px 10px',
                    borderRadius: 6, background: '#8B5CF6', border: 'none',
                    color: '#FFFFFF', fontSize: 12, fontWeight: 600, cursor: 'pointer'
                  }}
                >
                  <Save size={13} /> {isSaving ? 'Saving...' : 'Save'}
                </button>
              )}
            </div>
          </div>

          {/* Recipient Email Field */}
          <div style={{ marginBottom: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <label style={{ fontSize: 11, fontWeight: 600, color: 'rgba(255,255,255,0.4)', textTransform: 'uppercase' }}>Recipient Email</label>
              {!activeRecipient ? (
                <span style={{ fontSize: 11, fontWeight: 600, color: '#F87171', background: 'rgba(239,68,68,0.15)', padding: '2px 8px', borderRadius: 4 }}>
                  Required
                </span>
              ) : deliverable.contact_discovery?.verification_status === 'verified' ? (
                <span style={{ fontSize: 11, fontWeight: 600, color: '#10B981', background: 'rgba(16,185,129,0.15)', padding: '2px 8px', borderRadius: 4 }}>
                  Verified
                </span>
              ) : deliverable.contact_discovery?.verification_status === 'mx_confirmed' ? (
                <span style={{ fontSize: 11, fontWeight: 600, color: '#F59E0B', background: 'rgba(245,158,11,0.15)', padding: '2px 8px', borderRadius: 4 }}>
                  MX Confirmed — Review Required
                </span>
              ) : deliverable.contact_discovery?.verification_status === 'manually_supplied' ? (
                <span style={{ fontSize: 11, fontWeight: 600, color: '#60A5FA', background: 'rgba(96,165,250,0.15)', padding: '2px 8px', borderRadius: 4 }}>
                  Manually Supplied — Review Required
                </span>
              ) : null}
            </div>
            {isEditing ? (
              <input
                type="email"
                placeholder="founder@company.com"
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
                style={{
                  width: '100%', padding: '8px 12px', marginTop: 4,
                  background: 'rgba(0,0,0,0.4)', border: recipientEmail ? '1px solid rgba(139,92,246,0.4)' : '1px solid rgba(239,68,68,0.6)',
                  borderRadius: 6, color: '#FFFFFF', fontSize: 14
                }}
              />
            ) : (
              <div style={{ fontSize: 14, fontWeight: 500, marginTop: 4, color: activeRecipient ? '#FFFFFF' : '#F87171', fontFamily: activeRecipient ? 'monospace' : 'inherit' }}>
                {activeRecipient || '(Missing — click Edit or Discover Contact to provide recipient email)'}
              </div>
            )}

            {/* Contact Discovery Provenance Pill */}
            {deliverable.contact_discovery && (
              <div style={{
                marginTop: 8,
                padding: '6px 12px',
                background: 'rgba(255,255,255,0.02)',
                border: '1px solid rgba(255,255,255,0.06)',
                borderRadius: 6,
                fontSize: 11,
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                gap: 12,
                color: 'rgba(255,255,255,0.6)'
              }}>
                <span>
                  Method: <strong style={{ color: '#A78BFA' }}>{deliverable.contact_discovery.discovery_method || 'N/A'}</strong>
                </span>
                <span>
                  Status:{' '}
                  <strong style={{
                    color: deliverable.contact_discovery.verification_status === 'verified'
                      ? '#10B981'
                      : deliverable.contact_discovery.verification_status === 'mx_confirmed'
                      ? '#F59E0B'
                      : deliverable.contact_discovery.verification_status === 'manually_supplied'
                      ? '#60A5FA'
                      : '#EF4444'
                  }}>
                    {deliverable.contact_discovery.verification_status === 'verified'
                      ? 'Verified'
                      : deliverable.contact_discovery.verification_status === 'mx_confirmed'
                      ? 'MX Confirmed (Unverified Inbox)'
                      : deliverable.contact_discovery.verification_status === 'manually_supplied'
                      ? 'Manually Supplied (Unverified Mailbox)'
                      : (deliverable.contact_discovery.verification_status || 'Not Found')}
                  </strong>
                </span>
                {deliverable.contact_discovery.confidence_score !== undefined && deliverable.contact_discovery.confidence_score > 0 && (
                  <span>
                    Confidence: <strong style={{ color: '#FFFFFF' }}>{Math.round(deliverable.contact_discovery.confidence_score * 100)}%</strong>
                  </span>
                )}
                {deliverable.contact_discovery.source_url && (
                  <span style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={deliverable.contact_discovery.source_url}>
                    Source: {deliverable.contact_discovery.source_url}
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Subject Field */}
          <div style={{ marginBottom: 12 }}>
            <label style={{ fontSize: 11, fontWeight: 600, color: 'rgba(255,255,255,0.4)', textTransform: 'uppercase' }}>Subject</label>
            {isEditing ? (
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                style={{
                  width: '100%', padding: '8px 12px', marginTop: 4,
                  background: 'rgba(0,0,0,0.4)', border: '1px solid rgba(139,92,246,0.4)',
                  borderRadius: 6, color: '#FFFFFF', fontSize: 14
                }}
              />
            ) : (
              <div style={{ fontSize: 15, fontWeight: 600, marginTop: 4, color: '#FFFFFF' }}>{activeSubject || '(No Subject)'}</div>
            )}
          </div>

          {/* Body Field */}
          <div>
            <label style={{ fontSize: 11, fontWeight: 600, color: 'rgba(255,255,255,0.4)', textTransform: 'uppercase' }}>Body</label>
            {isEditing ? (
              <textarea
                rows={5}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                style={{
                  width: '100%', padding: '10px 12px', marginTop: 4,
                  background: 'rgba(0,0,0,0.4)', border: '1px solid rgba(139,92,246,0.4)',
                  borderRadius: 6, color: '#FFFFFF', fontSize: 14, lineHeight: 1.5, fontFamily: 'inherit'
                }}
              />
            ) : (
              <div style={{ fontSize: 14, lineHeight: 1.6, marginTop: 4, color: 'rgba(255,255,255,0.9)', whiteSpace: 'pre-wrap' }}>
                {activeBody}
              </div>
            )}
          </div>

          {/* Contextual Jarvis Revision Bar */}
          {task.status !== 'completed' && task.status !== 'executing' && (
            <div style={{
              marginTop: 16, paddingTop: 14, borderTop: '1px solid rgba(255,255,255,0.06)',
              display: 'flex', flexDirection: 'column', gap: 10
            }}>
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  type="text"
                  placeholder="Ask Jarvis to revise (e.g. 'Make it shorter', 'Mention their Series A')..."
                  value={reviseInstruction}
                  onChange={(e) => setReviseInstruction(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); handleReviseWithJarvis(); } }}
                  style={{
                    flex: 1, padding: '8px 12px', borderRadius: 8,
                    background: 'rgba(0,0,0,0.35)', border: '1px solid rgba(255,255,255,0.1)',
                    color: '#FFFFFF', fontSize: 13, outline: 'none'
                  }}
                />
                <button
                  type="button"
                  onClick={handleReviseWithJarvis}
                  disabled={!reviseInstruction.trim() || isRevising}
                  style={{
                    padding: '8px 14px', borderRadius: 8, fontSize: 12, fontWeight: 600,
                    background: reviseInstruction.trim() && !isRevising ? 'rgba(139,92,246,0.25)' : 'rgba(255,255,255,0.05)',
                    border: '1px solid rgba(139,92,246,0.35)',
                    color: reviseInstruction.trim() && !isRevising ? '#DDD6FE' : 'rgba(255,255,255,0.35)',
                    cursor: reviseInstruction.trim() && !isRevising ? 'pointer' : 'not-allowed'
                  }}
                >
                  {isRevising ? 'Revising...' : 'Revise'}
                </button>
              </div>

              {versionHistory.length > 1 && (
                <div>
                  <button
                    type="button"
                    onClick={() => setShowDiff(!showDiff)}
                    style={{
                      background: 'transparent', border: 'none', color: '#A78BFA',
                      fontSize: 12, fontWeight: 600, cursor: 'pointer', padding: 0
                    }}
                  >
                    {showDiff ? 'Hide' : 'Show'} Visual Diff & Version History ({versionHistory.length} versions)
                  </button>
                  {showDiff && (
                    <div style={{
                      marginTop: 8, padding: 12, borderRadius: 8,
                      background: 'rgba(0,0,0,0.4)', border: '1px solid rgba(255,255,255,0.08)',
                      display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, fontSize: 12
                    }}>
                      <div>
                        <div style={{ color: '#F87171', fontWeight: 600, marginBottom: 4 }}>
                          Previous (v{versionHistory[versionHistory.length - 2].version})
                        </div>
                        <div style={{ color: 'rgba(255,255,255,0.55)', whiteSpace: 'pre-wrap', lineHeight: 1.5 }}>
                          {versionHistory[versionHistory.length - 2].body}
                        </div>
                      </div>
                      <div>
                        <div style={{ color: '#34D399', fontWeight: 600, marginBottom: 4 }}>
                          Current (v{versionHistory[versionHistory.length - 1].version} · {versionHistory[versionHistory.length - 1].source})
                        </div>
                        <div style={{ color: 'rgba(255,255,255,0.9)', whiteSpace: 'pre-wrap', lineHeight: 1.5 }}>
                          {versionHistory[versionHistory.length - 1].body}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      ) : (task.status === 'running' || task.status === 'queued') ? (
        <div style={{
          background: 'rgba(255,255,255,0.02)', border: '1px dashed rgba(255,255,255,0.1)',
          borderRadius: 14, padding: 24, marginBottom: 20, textAlign: 'center'
        }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, color: '#A78BFA', fontSize: 14, fontWeight: 500 }}>
            <RotateCw size={16} className="animate-spin" /> Drafting personalized outreach & grounding claims...
          </div>
        </div>
      ) : null}

      {/* Quality Gate 5-Dimension Scorecard */}
      {critique && (() => {
        const getScoreColor = (score?: number | null) => {
          if (score === undefined || score === null) return 'rgba(255,255,255,0.7)';
          if (score >= 8.0) return '#10B981';
          if (score >= 6.0) return '#F59E0B';
          return '#EF4444';
        };

        const overall = typeof critique.overall_score === 'number' ? critique.overall_score : 10.0;
        const gScore = grounding && typeof grounding.grounding_score === 'number' ? grounding.grounding_score : (critique.hallucination_score !== undefined ? Math.round((1 - critique.hallucination_score) * 10) : 10.0);
        const pScore = typeof critique.personalization_score === 'number' ? critique.personalization_score : 10.0;
        const vpScore = typeof critique.cta_score === 'number' ? critique.cta_score : 10.0;
        const wScore = typeof critique.clarity_score === 'number' ? critique.clarity_score : 10.0;
        const isPass = critique.verdict === 'pass' || critique.verdict === 'verified';
        const isRejected = critique.verdict === 'rejected' || critique.verdict === 'fail';

        return (
          <div style={{
            background: 'rgba(255,255,255,0.02)', border: '1px solid rgba(255,255,255,0.06)',
            borderRadius: 12, padding: 16, marginBottom: 20
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 600, color: 'rgba(255,255,255,0.5)', textTransform: 'uppercase' }}>
                <ShieldCheck size={14} color={getScoreColor(overall)} /> Quality Gate Evaluation
                <span style={{
                  marginLeft: 6, padding: '2px 6px', borderRadius: 4, fontSize: 10, fontWeight: 700,
                  background: isPass ? 'rgba(16,185,129,0.15)' : 'rgba(239,68,68,0.15)',
                  color: isPass ? '#10B981' : '#F87171', border: `1px solid ${isPass ? 'rgba(16,185,129,0.3)' : 'rgba(239,68,68,0.3)'}`
                }}>
                  {isPass ? 'VERIFIED' : isRejected ? 'REJECTED' : 'NEEDS REVISION'}
                </span>
              </div>
              <span style={{ fontSize: 12, fontWeight: 700, color: getScoreColor(overall) }}>
                Overall Score: {overall.toFixed(1)}/10
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 8 }}>
              <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.02)', borderRadius: 8, textAlign: 'center' }}>
                <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)' }}>Grounding</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: getScoreColor(gScore), marginTop: 2 }}>
                  {gScore.toFixed(1)}/10
                </div>
              </div>
              <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.02)', borderRadius: 8, textAlign: 'center' }}>
                <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)' }}>Personalization</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: getScoreColor(pScore), marginTop: 2 }}>
                  {pScore.toFixed(1)}/10
                </div>
              </div>
              <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.02)', borderRadius: 8, textAlign: 'center' }}>
                <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)' }}>Value Prop</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: getScoreColor(vpScore), marginTop: 2 }}>
                  {vpScore.toFixed(1)}/10
                </div>
              </div>
              <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.02)', borderRadius: 8, textAlign: 'center' }}>
                <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)' }}>Writing Quality</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: getScoreColor(wScore), marginTop: 2 }}>
                  {wScore.toFixed(1)}/10
                </div>
              </div>
              <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.02)', borderRadius: 8, textAlign: 'center' }}>
                <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)' }}>Safety</div>
                <div style={{ fontSize: 13, fontWeight: 700, color: '#10B981', marginTop: 2 }}>
                  {critique.safety?.spam_score ? `Spam: ${critique.safety.spam_score}` : 'Zero Spam'}
                </div>
              </div>
            </div>

            {critique.issues && critique.issues.length > 0 && (
              <div style={{ marginTop: 12, padding: '8px 10px', background: 'rgba(239,68,68,0.08)', borderRadius: 6, border: '1px solid rgba(239,68,68,0.2)', fontSize: 12, color: '#FCA5A5' }}>
                <div style={{ fontWeight: 600, marginBottom: 2 }}>Quality Gate Issues Detected:</div>
                <ul style={{ margin: '4px 0 0 16px', padding: 0 }}>
                  {critique.issues.map((iss: any, idx: number) => (
                    <li key={idx} style={{ marginBottom: 2 }}>
                      {typeof iss === 'string' ? iss : iss.detail || iss.issue || JSON.stringify(iss)}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        );
      })()}

      {/* Accordions for Follow-ups and Research Sources */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 24 }}>
        {(serverFollowups.length > 0 || followups.length > 0) && (() => {
          const displayItems = serverFollowups.length > 0 ? serverFollowups : followups.map((f, i) => ({
            sequence_step: f.step || (i + 1),
            day_offset: f.day || f.delay_days || ((i + 1) * 3),
            subject: f.subject,
            body: f.body,
            status: 'drafted',
          }));

          const getFollowupBadge = (status: string, inDoubt?: boolean) => {
            if (inDoubt || status === 'uncertain') {
              return { label: 'Uncertain (Timeout)', bg: 'rgba(245,158,11,0.15)', border: 'rgba(245,158,11,0.3)', color: '#FBBF24' };
            }
            switch (status) {
              case 'accepted_by_provider':
                return { label: 'Accepted by Provider', bg: 'rgba(16,185,129,0.15)', border: 'rgba(16,185,129,0.3)', color: '#10B981' };
              case 'scheduled':
                return { label: 'Scheduled', bg: 'rgba(139,92,246,0.15)', border: 'rgba(139,92,246,0.3)', color: '#A78BFA' };
              case 'sending':
                return { label: 'Sending...', bg: 'rgba(59,130,246,0.15)', border: 'rgba(59,130,246,0.3)', color: '#60A5FA' };
              case 'cancelled':
                return { label: 'Cancelled', bg: 'rgba(107,114,128,0.15)', border: 'rgba(107,114,128,0.3)', color: '#9CA3AF' };
              case 'failed':
                return { label: 'Failed', bg: 'rgba(239,68,68,0.15)', border: 'rgba(239,68,68,0.3)', color: '#F87171' };
              case 'drafted':
              default:
                return { label: 'Drafted (Pending Approval)', bg: 'rgba(255,255,255,0.05)', border: 'rgba(255,255,255,0.1)', color: '#94A3B8' };
            }
          };

          return (
            <div style={{ background: 'rgba(255,255,255,0.02)', borderRadius: 8, border: '1px solid rgba(255,255,255,0.04)' }}>
              <button
                onClick={() => setShowFollowups(!showFollowups)}
                style={{
                  width: '100%', padding: '10px 14px', background: 'transparent', border: 'none',
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center', color: '#FFFFFF',
                  fontSize: 13, fontWeight: 600, cursor: 'pointer'
                }}
              >
                <span>Automated Drip Follow-ups ({displayItems.length})</span>
                {showFollowups ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
              </button>
              {showFollowups && (
                <div style={{ padding: '0 14px 14px', display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {nextAction && (
                    <div style={{
                      display: 'flex', alignItems: 'center', gap: 8, padding: '8px 12px',
                      borderRadius: 6, background: 'rgba(139,92,246,0.1)', border: '1px solid rgba(139,92,246,0.25)',
                      fontSize: 12, color: '#DDD6FE'
                    }}>
                      <Clock size={13} style={{ color: '#A78BFA' }} />
                      <span>Next Action: <strong>Step {nextAction.step}</strong> scheduled for <strong>{new Date(nextAction.scheduled_for).toLocaleDateString()}</strong> ({nextAction.status})</span>
                    </div>
                  )}
                  {displayItems.map((f: any, i: number) => {
                    const badge = getFollowupBadge(f.status, f.in_doubt === 1);
                    return (
                      <div key={i} style={{ padding: 10, background: 'rgba(0,0,0,0.3)', borderRadius: 6, fontSize: 13 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <span style={{ fontWeight: 600, color: '#A78BFA' }}>
                            Step {f.sequence_step || (i + 1)} (Day {f.day_offset || f.day}): {f.subject}
                          </span>
                          <span style={{
                            fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 4,
                            background: badge.bg, border: `1px solid ${badge.border}`, color: badge.color
                          }}>
                            {badge.label}
                          </span>
                        </div>
                        <div style={{ color: 'rgba(255,255,255,0.7)', lineHeight: 1.4, marginBottom: 4 }}>
                          {f.body}
                        </div>
                        {f.scheduled_for && (
                          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)', marginTop: 4 }}>
                            Scheduled for: {f.scheduled_for.replace('T', ' ').slice(0, 19)} UTC
                            {f.message_id ? ` • Msg ID: ${f.message_id}` : ''}
                            {f.last_error ? ` • Note: ${f.last_error}` : ''}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })()}

        {research && research.sources_used && research.sources_used.length > 0 && (
          <div style={{ background: 'rgba(255,255,255,0.02)', borderRadius: 8, border: '1px solid rgba(255,255,255,0.04)' }}>
            <button
              onClick={() => setShowSources(!showSources)}
              style={{
                width: '100%', padding: '10px 14px', background: 'transparent', border: 'none',
                display: 'flex', justifyContent: 'space-between', alignItems: 'center', color: '#FFFFFF',
                fontSize: 13, fontWeight: 600, cursor: 'pointer'
              }}
            >
              <span>Verified Research Provenance ({research.sources_used.length} sources)</span>
              {showSources ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>
            {showSources && (
              <div style={{ padding: '0 14px 14px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                {research.sources_used.map((url: string, i: number) => (
                  <a
                    key={i}
                    href={url}
                    target="_blank"
                    rel="noreferrer"
                    style={{
                      display: 'flex', alignItems: 'center', gap: 6, fontSize: 12,
                      color: '#A78BFA', textDecoration: 'none'
                    }}
                  >
                    <ExternalLink size={12} /> {url}
                  </a>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Primary Action Button (ATXP Ledger Approval) */}
      {(task.status === 'waiting_for_approval' || !deliverable.execution_result) && task.status !== 'running' && task.status !== 'queued' && task.status !== 'failed' && task.status !== 'cancelled' && deliverableType === 'email_outreach' && (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 8 }}>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 12 }}>
            <button
              onClick={handleApprove}
              disabled={isApproving || isQualityRejected || (activeChannel === 'email' && !activeRecipient) || !!deliverable.is_blocked}
              title={isQualityRejected ? 'Blocked by Quality Gate' : (activeChannel === 'email' && !activeRecipient ? 'Recipient email required' : (deliverable.is_blocked ? deliverable.blocker_reason : ''))}
              style={{
                display: 'flex', alignItems: 'center', gap: 8, padding: '10px 24px',
                borderRadius: 8,
                background: (isQualityRejected || (activeChannel === 'email' && !activeRecipient) || deliverable.is_blocked) ? 'rgba(139,92,246,0.2)' : '#8B5CF6',
                border: 'none',
                color: (isQualityRejected || (activeChannel === 'email' && !activeRecipient) || deliverable.is_blocked) ? 'rgba(255,255,255,0.4)' : '#FFFFFF',
                fontSize: 14, fontWeight: 700,
                cursor: (isQualityRejected || (activeChannel === 'email' && !activeRecipient) || deliverable.is_blocked) ? 'not-allowed' : 'pointer',
                boxShadow: (isQualityRejected || (activeChannel === 'email' && !activeRecipient) || deliverable.is_blocked) ? 'none' : '0 4px 14px rgba(139,92,246,0.4)',
                transition: 'all 0.15s ease'
              }}
            >
              <Send size={15} /> {isApproving ? 'Executing via ATXP...' : isQualityRejected ? 'Blocked by Quality Gate' : activeChannel === 'email' ? 'Approve & Send Email' : `Approve & Open ${activeChannel.toUpperCase()}`}
            </button>
          </div>
          {((activeChannel === 'email' && !activeRecipient) || deliverable.is_blocked) && (
            <div style={{ fontSize: 12, color: '#F87171', display: 'flex', alignItems: 'center', gap: 5 }}>
              <AlertCircle size={13} />
              Cannot execute outreach: valid recipient address must be provided first.
            </div>
          )}
          {actionError && (
            <div style={{
              marginTop: 6,
              padding: '10px 14px',
              borderRadius: 8,
              background: 'rgba(239,68,68,0.15)',
              border: '1px solid rgba(239,68,68,0.3)',
              color: '#F87171',
              fontSize: 13,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              maxWidth: '100%',
            }}>
              <AlertCircle size={16} style={{ flexShrink: 0 }} />
              <span>{actionError}</span>
            </div>
          )}
        </div>
      )}

      {task.status === 'completed' && deliverable.execution_result && (
        <div style={{
          display: 'flex', flexDirection: 'column', gap: 6, padding: '12px 16px',
          background: 'rgba(16,185,129,0.08)', border: '1px solid rgba(16,185,129,0.25)',
          borderRadius: 8, color: '#10B981', fontSize: 13
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700 }}>
            <CheckCircle2 size={16} />
            <span>
              {deliverable.execution_result?.status === 'accepted_by_provider'
                ? 'Accepted by Email Provider (Dispatch Confirmed)'
                : 'Execution Verified by ATXP Ledger'}
            </span>
          </div>
          {deliverable.execution_result?.message_id && (
            <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.7)', fontFamily: 'monospace' }}>
              Message ID: {deliverable.execution_result.message_id} • Provider: {deliverable.execution_result.provider || 'email_service'}
            </div>
          )}
          {deliverable.scheduled_followups && deliverable.scheduled_followups.length > 0 && (
            <div style={{ fontSize: 12, color: '#A78BFA', marginTop: 2 }}>
              ✓ {deliverable.scheduled_followups.length} automated drip follow-ups scheduled (active suppression guards enabled)
            </div>
          )}
          {nextAction && (
            <div style={{ fontSize: 12, color: '#DDD6FE', marginTop: 2, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Clock size={12} style={{ color: '#A78BFA' }} />
              <span>Next Action: Step {nextAction.step} scheduled for {new Date(nextAction.scheduled_for).toLocaleDateString()}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
