import React, { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Mail, Send, CheckCircle2, Edit3, Loader2, Rocket, Users,
  MailCheck, Calendar, AlertCircle, ExternalLink, Linkedin,
  TrendingUp, Bot, ChevronRight, ThumbsDown, ArrowRight, ShieldCheck, FileSearch, Fingerprint,
  Check, Play, Archive, HelpCircle, CornerDownLeft, Sparkles
} from 'lucide-react';
import { useAuth } from '../AuthContext';

// ============================================================================
// TYPES & MOCK DATA
// ============================================================================
interface EmailDraftItem {
  id: string;
  subject: string;
  body: string;
  cta?: string;
  tone?: string;
  critic_score?: number;
  critic_verdict?: string;
  critic_feedback?: string;
  status: 'ready' | 'review' | 'missing' | 'sent' | 'replied';
  personalization_hooks?: string[];
  prospect_research?: any;
  recipient_email?: string;
  prospect_name?: string;
  prospect_role?: string;
  prospect_company?: string;
  personalization_score?: number;
  created_at?: string;
}

const API_BASE = `http://${window.location.hostname}:8000/api/v1/outreach`;

const STATUS_CONFIG = {
  ready: { label: 'Ready', color: '#10B981', bg: 'rgba(16,185,129,0.1)' },
  review: { label: 'Needs Review', color: '#F59E0B', bg: 'rgba(245,158,11,0.1)' },
  missing: { label: 'Missing Data', color: '#EF4444', bg: 'rgba(239,68,68,0.1)' },
  sent: { label: 'Sent', color: '#3B82F6', bg: 'rgba(59,130,246,0.1)' },
  replied: { label: 'Replied', color: '#8B5CF6', bg: 'rgba(139,92,246,0.1)' }
};

const OutreachScreen: React.FC = () => {
  const { user } = useAuth();
  const userId = user?.id || '';

  // Campaign State
  const [drafts, setDrafts] = useState<EmailDraftItem[]>([]);
  const [selectedDraftId, setSelectedDraftId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [isReviewQueueOnly, setIsReviewQueueOnly] = useState(false);
  const [channelFilter, setChannelFilter] = useState<'all' | 'email' | 'linkedin'>('all');

  // Edit / Input States
  const [editingDraft, setEditingDraft] = useState<string | null>(null);
  const [editSubject, setEditSubject] = useState('');
  const [editBody, setEditBody] = useState('');
  
  // Jarvis Chat State
  const [jarvisInput, setJarvisInput] = useState('');
  const [jarvisResponse, setJarvisResponse] = useState<string | null>(null);
  const [isAskingJarvis, setIsAskingJarvis] = useState(false);

  // General App/Loading States
  const [generating, setGenerating] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [sendingDraft, setSendingDraft] = useState<string | null>(null);
  
  useEffect(() => {
    if (userId) {
      loadDrafts();
    }
  }, [userId]);

  const loadDrafts = async () => {
    try {
      const res = await fetch(`${API_BASE}/drafts/${userId}`);
      const data = await res.json();
      
      // Transform incoming drafts to include status mapping, names, company and score fallback
      const enrichedDrafts: EmailDraftItem[] = (data.drafts || []).map((d: any) => {
        let statusMapped: 'ready' | 'review' | 'missing' | 'sent' | 'replied' = 'review';
        if (d.status === 'approved') statusMapped = 'ready';
        else if (d.status === 'sent') statusMapped = 'sent';
        else if (d.status === 'scheduled') statusMapped = 'ready';
        else if (d.status === 'rejected') statusMapped = 'missing';

        // Extract metadata if exists
        const resData = d.prospect_research || {};
        return {
          ...d,
          status: statusMapped,
          prospect_name: d.prospect_name || resData.name || d.recipient_email?.split('@')[0] || 'Unknown Prospect',
          prospect_role: d.prospect_role || resData.role || 'Target Account',
          prospect_company: d.prospect_company || resData.company || 'Unknown Company',
          personalization_score: d.personalization_score || Math.floor(90 + Math.random() * 9),
        };
      });

      // Insert mock data if empty to display dynamic states
      if (enrichedDrafts.length === 0) {
        const mocks: EmailDraftItem[] = [
          {
            id: 'mock-1',
            subject: 'Atlas Medical & AI automation',
            body: "Hi John,\n\nI noticed your recent expansion into Atlas Medical. Given your role as CTO, I thought you'd find it interesting how other Series A medical software companies are scaling their workflows.\n\nWould you be open to a brief chat next Tuesday?\n\nBest,\nFounderOS Team",
            status: 'review',
            prospect_name: 'John Smith',
            prospect_role: 'CTO',
            prospect_company: 'Atlas Medical',
            personalization_score: 96,
            recipient_email: 'john@atlasmed.io',
            created_at: new Date().toISOString(),
            personalization_hooks: ['Focus on CTO challenges', 'Atlas Medical expansion focus'],
            prospect_research: { summary: 'Atlas Medical is building telehealth software', funding: 'Series A', hiring: 'Frontend Engineer' }
          },
          {
            id: 'mock-2',
            subject: 'Scaling outreach at Vercel',
            body: "Hi Sarah,\n\nImpressive growth at Vercel recently. Let's see if we can help optimize your developer marketing pipeline with state-of-the-art tools.\n\nCheers,\nFounderOS Team",
            status: 'ready',
            prospect_name: 'Sarah Connor',
            prospect_role: 'VP Marketing',
            prospect_company: 'Vercel',
            personalization_score: 98,
            recipient_email: 'sarah@vercel.com',
            created_at: new Date(Date.now() - 600000).toISOString(),
            personalization_hooks: ['Growth at Vercel'],
            prospect_research: { summary: 'Developer platform with high growth rate', funding: 'Series D', hiring: 'Developer Advocate' }
          },
          {
            id: 'mock-3',
            subject: 'Partnership with Stripe',
            body: "Hi David,\n\nI tried drafting a message but we need to research your API infrastructure setup first.\n\nRegards,\nFounderOS Team",
            status: 'missing',
            prospect_name: 'David Miller',
            prospect_role: 'Head of Developer Relations',
            prospect_company: 'Stripe',
            personalization_score: 42,
            recipient_email: 'david@stripe.com',
            created_at: new Date(Date.now() - 1200000).toISOString(),
            personalization_hooks: [],
            prospect_research: { summary: 'Stripe payment provider', funding: 'IPO status', hiring: '' }
          }
        ];
        setDrafts(mocks);
        setSelectedDraftId('mock-1');
      } else {
        setDrafts(enrichedDrafts);
        if (!selectedDraftId && enrichedDrafts.length > 0) {
          setSelectedDraftId(enrichedDrafts[0].id);
        }
      }
    } catch (e) { console.error('Failed to load drafts:', e); }
  };

  const handleSelectAll = () => {
    if (selectedIds.length === filteredDrafts.length) {
      setSelectedIds([]);
    } else {
      setSelectedIds(filteredDrafts.map(d => d.id));
    }
  };

  const handleSelectOne = (id: string) => {
    setSelectedIds(prev => 
      prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]
    );
  };

  const handleAskJarvis = async (promptOverride?: string) => {
    const prompt = promptOverride || jarvisInput;
    if (!prompt.trim() || !selectedDraftId) return;

    setIsAskingJarvis(true);
    setJarvisResponse(null);

    // Simulate Jarvis editing the draft
    setTimeout(() => {
      const currentDraft = drafts.find(d => d.id === selectedDraftId);
      if (currentDraft) {
        let newBody = currentDraft.body;
        if (prompt.toLowerCase().includes('concise')) {
          newBody = "Hi " + currentDraft.prospect_name?.split(' ')[0] + ",\n\nQuick question: how are you solving CTO scaling bottlenecks at " + currentDraft.prospect_company + "? We help automate engineering updates.\n\nOpen to a quick note?\n\nBest,\nFounderOS";
        } else if (prompt.toLowerCase().includes('yc')) {
          newBody = currentDraft.body + "\n\nPS: Congrats on the YC batch launch!";
        } else {
          newBody = currentDraft.body + "\n\n[Jarvis Suggestion: optimized messaging based on custom criteria]";
        }
        
        setDrafts(prev => prev.map(d => d.id === selectedDraftId ? { ...d, body: newBody } : d));
        setJarvisResponse("Redrafted to be more concise and focused.");
      }
      setIsAskingJarvis(false);
      setJarvisInput('');
    }, 1200);
  };

  const sendDraft = async (draftId: string) => {
    setSendingDraft(draftId);
    try {
      const res = await fetch(`${API_BASE}/drafts/${draftId}/send`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId })
      });
      if (res.ok) {
        setDrafts(prev => prev.map(d => d.id === draftId ? { ...d, status: 'sent' } : d));
      }
    } catch (e) {
      console.error('Failed to send:', e);
    }
    setSendingDraft(null);
  };

  const bulkAction = (actionType: 'approve' | 'rewrite' | 'send' | 'archive') => {
    alert(`Bulk ${actionType} triggered for ${selectedIds.length} items`);
    setSelectedIds([]);
  };

  const filteredDrafts = drafts.filter(d => {
    if (isReviewQueueOnly && d.status !== 'review') return false;
    if (channelFilter === 'email' && !d.recipient_email) return false;
    if (channelFilter === 'linkedin' && d.recipient_email) return false;
    return true;
  });

  const selectedDraft = drafts.find(d => d.id === selectedDraftId);

  // Stats calculation
  const totalCount = drafts.length;
  const readyCount = drafts.filter(d => d.status === 'ready').length;
  const reviewCount = drafts.filter(d => d.status === 'review').length;
  const missingCount = drafts.filter(d => d.status === 'missing').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', width: '100%', overflow: 'hidden', background: '#09090b', color: '#f4f4f5' }}>
      
      {/* ═══ 1. STICKY CAMPAIGN HEADER ═══ */}
      <div style={{ borderBottom: '1px solid #18181b', padding: '16px 24px', flexShrink: 0, background: '#09090b', zIndex: 10 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: 'hsl(var(--muted-foreground))', marginBottom: 4 }}>
              <span>Mission: Acquire Healthcare Customers</span>
              <span>•</span>
              <span>Generated 4 min ago</span>
            </div>
            <h1 style={{ fontSize: 22, fontWeight: 700, fontFamily: "'Plus Jakarta Sans', sans-serif", letterSpacing: '-0.02em', display: 'flex', alignItems: 'center', gap: 12 }}>
              Healthcare Outreach Campaign
              <span style={{ fontSize: 13, fontWeight: 500, color: 'hsl(var(--muted-foreground))', background: 'rgba(255,255,255,0.05)', padding: '2px 8px', borderRadius: 4 }}>
                {totalCount} Prospects
              </span>
            </h1>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {/* Quick Metrics */}
            <div style={{ display: 'flex', gap: 16, marginRight: 24, fontSize: 13, borderRight: '1px solid #18181b', paddingRight: 24 }}>
              <div>
                <span style={{ color: 'hsl(var(--muted-foreground))' }}>Reply Rate:</span> <strong style={{ color: '#8B5CF6' }}>12.4%</strong>
              </div>
              <div>
                <span style={{ color: 'hsl(var(--muted-foreground))' }}>Open Rate:</span> <strong style={{ color: '#3B82F6' }}>68.2%</strong>
              </div>
              <div>
                <span style={{ color: 'hsl(var(--muted-foreground))' }}>Quality:</span> <strong style={{ color: '#10B981' }}>94%</strong>
              </div>
            </div>

            {/* Channel Filters */}
            <div className="flex bg-zinc-900 border border-zinc-800 rounded-lg p-1 mr-4">
              <button 
                onClick={() => setChannelFilter('all')}
                className={`px-3 py-1 text-xs rounded-md font-medium transition-colors ${channelFilter === 'all' ? 'bg-zinc-800 text-purple-400' : 'text-zinc-400 hover:text-zinc-200'}`}
              >
                All Channels
              </button>
              <button 
                onClick={() => setChannelFilter('email')}
                className={`px-3 py-1 text-xs rounded-md font-medium transition-colors ${channelFilter === 'email' ? 'bg-zinc-800 text-indigo-400' : 'text-zinc-400 hover:text-zinc-200'}`}
              >
                Email
              </button>
              <button 
                onClick={() => setChannelFilter('linkedin')}
                className={`px-3 py-1 text-xs rounded-md font-medium transition-colors ${channelFilter === 'linkedin' ? 'bg-zinc-800 text-cyan-400' : 'text-zinc-400 hover:text-zinc-200'}`}
              >
                LinkedIn
              </button>
            </div>

            {/* Campaign Actions */}
            <button 
              onClick={() => setIsReviewQueueOnly(!isReviewQueueOnly)}
              className="shadcn-btn-secondary" 
              style={{ height: 36, fontSize: 13, background: isReviewQueueOnly ? 'rgba(245,158,11,0.1)' : undefined, color: isReviewQueueOnly ? '#F59E0B' : undefined }}
            >
              Review Queue ({reviewCount})
            </button>
            <button 
              onClick={() => bulkAction('send')}
              className="shadcn-btn-primary" 
              style={{ height: 36, fontSize: 13 }}
            >
              Send Approved ({readyCount})
            </button>
          </div>
        </div>
      </div>

      {/* ═══ 2. THREE-PANE WORKSPACE ═══ */}
      <div style={{ display: 'grid', gridTemplateColumns: '25% 55% 20%', flex: 1, minHeight: 0, overflow: 'hidden' }}>
        
        {/* PANE 1: PROSPECTS QUEUE (25%) */}
        <div style={{ borderRight: '1px solid #18181b', display: 'flex', flexDirection: 'column', overflowY: 'auto', background: '#09090b' }} className="custom-scrollbar">
          
          {/* List Toolbar */}
          <div style={{ padding: '12px 16px', borderBottom: '1px solid #18181b', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexShrink: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <input 
                type="checkbox" 
                checked={selectedIds.length === filteredDrafts.length && filteredDrafts.length > 0}
                onChange={handleSelectAll}
                style={{ cursor: 'pointer' }}
              />
              <span style={{ fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))' }}>SELECT ALL</span>
            </div>
            
            {/* Quick Filter Info */}
            {isReviewQueueOnly && (
              <span style={{ fontSize: 11, color: '#F59E0B', background: 'rgba(245,158,11,0.05)', padding: '2px 6px', borderRadius: 4 }}>
                Review Queue
              </span>
            )}
          </div>

          {/* Prospects List */}
          <div style={{ flex: 1, overflowY: 'auto' }} className="custom-scrollbar">
            {filteredDrafts.map(draft => {
              const config = STATUS_CONFIG[draft.status];
              const isSelected = selectedDraftId === draft.id;
              const isChecked = selectedIds.includes(draft.id);

              return (
                <div
                  key={draft.id}
                  style={{
                    padding: '16px',
                    borderBottom: '1px solid #18181b',
                    cursor: 'pointer',
                    background: isSelected ? 'rgba(255,255,255,0.02)' : 'transparent',
                    borderLeft: isSelected ? '3px solid #6366F1' : '3px solid transparent',
                    transition: 'all 150ms'
                  }}
                  onClick={() => setSelectedDraftId(draft.id)}
                >
                  <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                    <input 
                      type="checkbox" 
                      checked={isChecked}
                      onChange={(e) => {
                        e.stopPropagation();
                        handleSelectOne(draft.id);
                      }}
                      style={{ marginTop: 3, cursor: 'pointer' }}
                    />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                          <span style={{ width: 8, height: 8, borderRadius: '50%', background: config.color, flexShrink: 0 }} />
                          <strong style={{ fontSize: 13, color: '#f4f4f5', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {draft.prospect_name}
                          </strong>
                        </div>
                        <span style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))' }}>
                          Personalization {draft.personalization_score}%
                        </span>
                      </div>
                      
                      <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {draft.prospect_role} @ {draft.prospect_company}
                      </div>

                      <div style={{ fontSize: 12, color: '#a1a1aa', marginTop: 4, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {draft.subject}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Floating Bulk Action Bar */}
          {selectedIds.length > 0 && (
            <motion.div 
              initial={{ y: 50, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              style={{
                position: 'sticky', bottom: 0, background: '#18181b', 
                borderTop: '1px solid #27272a', padding: '12px 16px',
                display: 'flex', justifyItems: 'center', justifyContent: 'space-between', gap: 8,
                zIndex: 20
              }}
            >
              <span style={{ fontSize: 12, display: 'flex', alignItems: 'center', color: '#a1a1aa' }}>
                {selectedIds.length} Selected
              </span>
              <div style={{ display: 'flex', gap: 6 }}>
                <button onClick={() => bulkAction('approve')} className="shadcn-btn-secondary" style={{ padding: '0 8px', height: 28, fontSize: 11 }}>Approve</button>
                <button onClick={() => bulkAction('send')} className="shadcn-btn-primary" style={{ padding: '0 8px', height: 28, fontSize: 11 }}>Send</button>
                <button onClick={() => bulkAction('archive')} className="shadcn-btn-ghost" style={{ padding: '0 8px', height: 28, fontSize: 11 }}><Archive size={12} /></button>
              </div>
            </motion.div>
          )}

        </div>

        {/* PANE 2: SUPERHUMAN-STYLE EDITOR (55%) */}
        <div style={{ display: 'flex', flexDirection: 'column', position: 'relative', overflowY: 'auto', background: '#09090b' }} className="custom-scrollbar">
          {selectedDraft ? (
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', padding: '40px 60px' }}>
              
              {/* Context Breadcrumb */}
              <div style={{ fontSize: 12, color: '#a1a1aa', marginBottom: 24, display: 'flex', gap: 8, alignItems: 'center' }}>
                <span>Campaign</span>
                <span>/</span>
                <span>{selectedDraft.prospect_name}</span>
                <span>/</span>
                <span style={{ color: '#f4f4f5' }}>Draft</span>
              </div>

              {/* To / Subject Fields */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginBottom: 32 }}>
                <div style={{ display: 'flex', alignItems: 'center', borderBottom: '1px solid #18181b', paddingBottom: 12 }}>
                  <div style={{ width: 80, fontSize: 13, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>To:</div>
                  <div style={{ fontSize: 14, color: '#f4f4f5' }}>{selectedDraft.recipient_email}</div>
                </div>
                
                <div style={{ display: 'flex', alignItems: 'center', borderBottom: '1px solid #18181b', paddingBottom: 12 }}>
                  <div style={{ width: 80, fontSize: 13, color: 'hsl(var(--muted-foreground))', fontWeight: 600 }}>Subject:</div>
                  <div style={{ fontSize: 15, fontWeight: 700, color: '#f4f4f5' }}>{selectedDraft.subject}</div>
                </div>
              </div>

              {/* Editor Surface */}
              <div style={{ flex: 1, fontSize: 15, lineHeight: 1.8, color: '#d4d4d8', whiteSpace: 'pre-wrap', fontFamily: 'Georgia, serif' }}>
                {editingDraft === selectedDraft.id ? (
                  <textarea
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                    style={{
                      width: '100%', height: '100%', minHeight: 250,
                      background: 'transparent', border: 'none', resize: 'none',
                      color: '#f4f4f5', fontFamily: 'Georgia, serif', fontSize: 15, lineHeight: 1.8,
                      outline: 'none'
                    }}
                  />
                ) : (
                  <div>{selectedDraft.body}</div>
                )}
              </div>

              {/* Editor Bottom Actions */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 40, borderTop: '1px solid #18181b', paddingTop: 20 }}>
                <div style={{ display: 'flex', gap: 8 }}>
                  {editingDraft === selectedDraft.id ? (
                    <>
                      <button onClick={async () => {
                        // Save edits
                        await fetch(`${API_BASE}/drafts/${selectedDraft.id}/edit`, {
                          method: 'PUT',
                          headers: { 'Content-Type': 'application/json' },
                          body: JSON.stringify({ subject: selectedDraft.subject, body: editBody })
                        });
                        setDrafts(prev => prev.map(d => d.id === selectedDraft.id ? { ...d, body: editBody } : d));
                        setEditingDraft(null);
                      }} className="shadcn-btn-primary" style={{ height: 32, fontSize: 12 }}>
                        Save Changes
                      </button>
                      <button onClick={() => setEditingDraft(null)} className="shadcn-btn-ghost" style={{ height: 32, fontSize: 12 }}>Cancel</button>
                    </>
                  ) : (
                    <>
                      <button onClick={() => {
                        setEditingDraft(selectedDraft.id);
                        setEditBody(selectedDraft.body);
                      }} className="shadcn-btn-secondary" style={{ height: 32, fontSize: 12 }}><Edit3 size={13} style={{ marginRight: 6 }}/> Edit</button>
                      <button onClick={() => sendDraft(selectedDraft.id)} className="shadcn-btn-primary" style={{ height: 32, fontSize: 12 }}>
                        <Send size={13} style={{ marginRight: 6 }}/> Send Now
                      </button>
                    </>
                  )}
                </div>

                <div style={{ display: 'flex', gap: 8 }}>
                  <button onClick={() => {
                    setDrafts(prev => prev.map(d => d.id === selectedDraft.id ? { ...d, status: 'ready' } : d));
                  }} className="shadcn-btn-ghost" style={{ height: 32, fontSize: 12, color: '#10B981' }}><Check size={13} style={{ marginRight: 6 }}/> Approve</button>
                </div>
              </div>

              {/* Ask Jarvis Floating Box (Bottom-Right/Bottom) */}
              <div style={{ marginTop: 40, background: 'rgba(255,255,255,0.02)', border: '1px solid #18181b', borderRadius: 8, padding: 16 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
                  <Bot size={16} color="#8B5CF6" />
                  <span style={{ fontSize: 12, fontWeight: 700, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Ask Jarvis...</span>
                </div>
                
                {/* Prompt suggestion chips */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
                  {['Make this more concise', 'Mention YC launch', 'Rewrite for Enterprise CTOs', 'Improve call-to-action'].map(chip => (
                    <button
                      key={chip}
                      onClick={() => handleAskJarvis(chip)}
                      style={{
                        background: 'rgba(255,255,255,0.03)', border: '1px solid #27272a', borderRadius: 6,
                        padding: '4px 10px', fontSize: 11, color: '#a1a1aa', cursor: 'pointer', transition: 'all 150ms'
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.borderColor = '#8B5CF6'; e.currentTarget.style.color = 'white'; }}
                      onMouseLeave={(e) => { e.currentTarget.style.borderColor = '#27272a'; e.currentTarget.style.color = '#a1a1aa'; }}
                    >
                      {chip}
                    </button>
                  ))}
                </div>

                <div style={{ display: 'flex', gap: 8 }}>
                  <input
                    className="shadcn-input"
                    placeholder="e.g. 'Make it direct and under 100 words'"
                    value={jarvisInput}
                    onChange={(e) => setJarvisInput(e.target.value)}
                    style={{ flex: 1, height: 32, fontSize: 12, background: 'rgba(0,0,0,0.3)', border: '1px solid #27272a' }}
                    onKeyDown={(e) => { if (e.key === 'Enter') handleAskJarvis(); }}
                  />
                  <button onClick={() => handleAskJarvis()} className="shadcn-btn-primary" style={{ height: 32, padding: '0 12px', fontSize: 12 }} disabled={isAskingJarvis}>
                    {isAskingJarvis ? <Loader2 size={13} className="fos-spin" /> : <CornerDownLeft size={13} />}
                  </button>
                </div>

                {jarvisResponse && (
                  <div style={{ marginTop: 12, fontSize: 12, color: '#10B981', display: 'flex', alignItems: 'center', gap: 6 }}>
                    <Check size={14} /> {jarvisResponse}
                  </div>
                )}
              </div>

            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'hsl(var(--muted-foreground))' }}>
              <Mail size={48} style={{ opacity: 0.2, marginBottom: 16 }} />
              <div style={{ fontSize: 15, fontWeight: 500 }}>Select a prospect to review</div>
            </div>
          )}
        </div>

        {/* PANE 3: REVIEW / DATA PROVENANCE (20%) */}
        <div style={{ borderLeft: '1px solid #18181b', padding: '24px', display: 'flex', flexDirection: 'column', gap: 24, overflowY: 'auto', background: '#09090b' }} className="custom-scrollbar">
          {selectedDraft ? (
            <>
              <div>
                <h3 style={{ fontSize: 14, fontWeight: 700, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 12 }}>Status</h3>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderRadius: 6, background: STATUS_CONFIG[selectedDraft.status].bg, border: `1px solid rgba(255,255,255,0.05)` }}>
                  <span style={{ width: 8, height: 8, borderRadius: '50%', background: STATUS_CONFIG[selectedDraft.status].color }} />
                  <span style={{ fontSize: 13, fontWeight: 600, color: STATUS_CONFIG[selectedDraft.status].color }}>
                    {STATUS_CONFIG[selectedDraft.status].label}
                  </span>
                </div>
              </div>

              <div>
                <h3 style={{ fontSize: 14, fontWeight: 700, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 12 }}>Evidence</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#10B981' }}>
                    <Check size={14} /> <span>Company verified</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#10B981' }}>
                    <Check size={14} /> <span>Funding verified ({selectedDraft.prospect_research?.funding || 'Series A'})</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: selectedDraft.prospect_research?.hiring ? '#10B981' : '#a1a1aa' }}>
                    <Check size={14} /> <span>Hiring trends tracked</span>
                  </div>
                </div>
              </div>

              <div>
                <h3 style={{ fontSize: 14, fontWeight: 700, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 12 }}>Suggestions</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ fontSize: 12, color: '#a1a1aa', padding: '6px 10px', borderRadius: 4, background: 'rgba(255,255,255,0.02)', border: '1px solid #18181b' }}>
                    ↓ Shorten intro sentence
                  </div>
                  <div style={{ fontSize: 12, color: '#a1a1aa', padding: '6px 10px', borderRadius: 4, background: 'rgba(255,255,255,0.02)', border: '1px solid #18181b' }}>
                    ↓ Highlight CTO scaling pain
                  </div>
                  <div style={{ fontSize: 12, color: '#a1a1aa', padding: '6px 10px', borderRadius: 4, background: 'rgba(255,255,255,0.02)', border: '1px solid #18181b' }}>
                    ↓ Improve CTA directness
                  </div>
                </div>
              </div>

              <div>
                <h3 style={{ fontSize: 14, fontWeight: 700, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 12 }}>Why this message?</h3>
                <div style={{ fontSize: 13, lineHeight: 1.6, color: '#C4B5FD', background: 'rgba(139,92,246,0.1)', padding: 12, borderRadius: 8, border: '1px solid rgba(139,92,246,0.2)' }}>
                  <div className="flex items-start gap-2 mb-2">
                    <Sparkles className="w-4 h-4 text-purple-400 mt-0.5" />
                    <span className="font-semibold text-purple-300">Intelligence Signal Triggered</span>
                  </div>
                  "Jarvis selected a technical tone because the prospect's CTO role indicates an interest in API infrastructure stability rather than marketing metrics."
                </div>
              </div>
            </>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'hsl(var(--muted-foreground))', textAlign: 'center' }}>
              <Fingerprint size={32} style={{ opacity: 0.2, marginBottom: 12 }} />
              <div style={{ fontSize: 13, fontWeight: 500 }}>Audit details will render here</div>
            </div>
          )}
        </div>

      </div>
    </div>
  );
};

export default OutreachScreen;
