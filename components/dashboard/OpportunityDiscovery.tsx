import React, { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Sparkles, Rocket, Target, Search, Users,
  CheckCircle2, Circle, Loader2, ArrowRight,
  Building2, Zap, TrendingUp, ChevronRight
} from 'lucide-react';

/**
 * OpportunityDiscovery — The guided onboarding + live scanner for FounderOS.
 *
 * States:
 *   1. ONBOARDING   — Guided form: "Tell me about your startup"
 *   2. SCANNING      — Real-time scanning animation (consumes streaming NDJSON from /api/v1/dashboard/scan)
 *   3. RESULTS       — Summary of discovered opportunities with CTA to view CRM
 */

type Phase = 'onboarding' | 'scanning' | 'results';

interface ScanStep {
  label: string;
  status: 'pending' | 'active' | 'done';
}

interface DiscoveredLead {
  name: string;
  company: string;
  role: string;
  email?: string;
  score?: number;
  prospect_id?: string;
}

interface ScanResult {
  total_found: number;
  total_qualified: number;
  total_saved: number;
  leads: DiscoveredLead[];
  query: string;
}

interface OpportunityDiscoveryProps {
  onComplete: () => void; // Called after scan finishes, lets HomeScreen refresh
  onNavigate?: (screen: string) => void;
}

const OpportunityDiscovery: React.FC<OpportunityDiscoveryProps> = ({ onComplete, onNavigate }) => {
  const [phase, setPhase] = useState<Phase>('onboarding');

  // Onboarding form
  const [description, setDescription] = useState('');
  const [icp, setIcp] = useState('');
  const [goal, setGoal] = useState('');

  // Scanning state
  const [scanSteps, setScanSteps] = useState<ScanStep[]>([
    { label: 'Analyzing startup profile & ICP', status: 'pending' },
    { label: 'Searching funding events & triggers', status: 'pending' },
    { label: 'Running agentic deep research', status: 'pending' },
    { label: 'Qualifying prospects', status: 'pending' },
  ]);

  // Results
  const [scanResult, setScanResult] = useState<ScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const isFormValid = description.trim().length > 5 && icp.trim().length > 5;

  // ── Start the real scan ──
  const startScan = async () => {
    setPhase('scanning');
    setError(null);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const token = localStorage.getItem('auth_token');
      const res = await fetch('http://localhost:8000/api/v1/dashboard/scan', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
        body: JSON.stringify({ description, icp, goal: goal || 'Find qualified leads' }),
        signal: controller.signal,
      });

      if (!res.ok) throw new Error(`Scan failed (${res.status})`);

      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n');
          buffer = lines.pop() || '';

          for (const line of lines) {
            if (!line.trim()) continue;
            try {
              const data = JSON.parse(line);
              if (data.type === 'status') {
                const stepIdx = (data.step || 1) - 1;
                setScanSteps(prev => prev.map((s, i) => ({
                  ...s,
                  status: i < stepIdx ? 'done' : i === stepIdx ? 'active' : 'pending',
                })));
              } else if (data.type === 'result') {
                // Mark all steps done
                setScanSteps(prev => prev.map(s => ({ ...s, status: 'done' as const })));
                setScanResult(data as ScanResult);
                setTimeout(() => setPhase('results'), 800);
              } else if (data.type === 'error') {
                setError(data.message);
              }
            } catch { /* skip parse errors */ }
          }
        }
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        setError(err.message || 'Scan failed unexpectedly.');
      }
    }
  };

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  // ── ONBOARDING PHASE ──
  if (phase === 'onboarding') {
    return (
      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
        style={{
          width: '100%',
          maxWidth: 680,
          margin: '0 auto',
        }}
      >
        {/* Hero card */}
        <div style={{
          background: 'linear-gradient(135deg, rgba(99,102,241,0.08), rgba(16,185,129,0.06))',
          border: '1px solid rgba(99,102,241,0.15)',
          borderRadius: 28,
          padding: '48px 40px',
          position: 'relative',
          overflow: 'hidden',
        }}>
          {/* Ambient glow */}
          <div style={{
            position: 'absolute', top: -60, right: -60, width: 200, height: 200,
            background: 'radial-gradient(circle, rgba(99,102,241,0.15), transparent 70%)',
            borderRadius: '50%', filter: 'blur(40px)', pointerEvents: 'none',
          }} />

          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 24 }}>
            <div style={{
              width: 48, height: 48, borderRadius: 16,
              background: 'linear-gradient(135deg, #6366F1, #10B981)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              boxShadow: '0 8px 24px rgba(99,102,241,0.3)',
            }}>
              <Rocket size={24} color="white" />
            </div>
            <div>
              <h2 style={{ fontSize: 24, fontWeight: 800, letterSpacing: '-0.03em', color: 'white', margin: 0 }}>
                Let me find your opportunities
              </h2>
              <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.5)', margin: '4px 0 0 0' }}>
                2 minutes to set up • Real AI-powered research
              </p>
            </div>
          </div>

          {/* Form */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24, position: 'relative', zIndex: 1 }}>
            {/* Step 1: Description */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <label style={{
                fontSize: 13, fontWeight: 700, color: 'rgba(255,255,255,0.7)',
                display: 'flex', alignItems: 'center', gap: 8,
                textTransform: 'uppercase', letterSpacing: '0.06em',
              }}>
                <Building2 size={14} />
                What are you building?
              </label>
              <textarea
                rows={2}
                placeholder="e.g. An AI-powered CRM for startup founders that automates outreach and follow-ups"
                value={description}
                onChange={e => setDescription(e.target.value)}
                style={{
                  width: '100%', padding: '14px 18px', borderRadius: 14,
                  background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)',
                  color: 'white', fontSize: 15, resize: 'none', outline: 'none',
                  fontFamily: "'Inter', sans-serif", lineHeight: 1.6,
                  transition: 'border-color 0.2s',
                }}
                onFocus={e => e.target.style.borderColor = 'rgba(99,102,241,0.5)'}
                onBlur={e => e.target.style.borderColor = 'rgba(255,255,255,0.1)'}
              />
            </div>

            {/* Step 2: ICP */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <label style={{
                fontSize: 13, fontWeight: 700, color: 'rgba(255,255,255,0.7)',
                display: 'flex', alignItems: 'center', gap: 8,
                textTransform: 'uppercase', letterSpacing: '0.06em',
              }}>
                <Target size={14} />
                Who is your ideal customer?
              </label>
              <textarea
                rows={2}
                placeholder="e.g. Seed-stage B2B SaaS founders in the US and India who are actively fundraising or recently launched"
                value={icp}
                onChange={e => setIcp(e.target.value)}
                style={{
                  width: '100%', padding: '14px 18px', borderRadius: 14,
                  background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)',
                  color: 'white', fontSize: 15, resize: 'none', outline: 'none',
                  fontFamily: "'Inter', sans-serif", lineHeight: 1.6,
                  transition: 'border-color 0.2s',
                }}
                onFocus={e => e.target.style.borderColor = 'rgba(99,102,241,0.5)'}
                onBlur={e => e.target.style.borderColor = 'rgba(255,255,255,0.1)'}
              />
            </div>

            {/* Step 3: Goal (optional) */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <label style={{
                fontSize: 13, fontWeight: 700, color: 'rgba(255,255,255,0.7)',
                display: 'flex', alignItems: 'center', gap: 8,
                textTransform: 'uppercase', letterSpacing: '0.06em',
              }}>
                <Zap size={14} />
                Goal <span style={{ fontWeight: 400, fontSize: 11, color: 'rgba(255,255,255,0.35)' }}>(optional)</span>
              </label>
              <input
                placeholder="e.g. Get 5 meetings this month"
                value={goal}
                onChange={e => setGoal(e.target.value)}
                style={{
                  width: '100%', padding: '14px 18px', borderRadius: 14,
                  background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)',
                  color: 'white', fontSize: 15, outline: 'none',
                  fontFamily: "'Inter', sans-serif",
                  transition: 'border-color 0.2s',
                }}
                onFocus={e => e.target.style.borderColor = 'rgba(99,102,241,0.5)'}
                onBlur={e => e.target.style.borderColor = 'rgba(255,255,255,0.1)'}
              />
            </div>

            {/* CTA */}
            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={startScan}
              disabled={!isFormValid}
              style={{
                width: '100%', padding: '16px 0', borderRadius: 16, border: 'none',
                background: isFormValid
                  ? 'linear-gradient(135deg, #6366F1, #10B981)'
                  : 'rgba(255,255,255,0.06)',
                color: isFormValid ? 'white' : 'rgba(255,255,255,0.3)',
                fontSize: 17, fontWeight: 800, cursor: isFormValid ? 'pointer' : 'not-allowed',
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10,
                boxShadow: isFormValid ? '0 8px 32px rgba(99,102,241,0.3)' : 'none',
                transition: 'all 0.3s ease',
                marginTop: 8,
              }}
            >
              <Sparkles size={20} />
              Analyze Startup & Find Opportunities
              <ArrowRight size={18} />
            </motion.button>
          </div>
        </div>
      </motion.div>
    );
  }

  // ── SCANNING PHASE ──
  if (phase === 'scanning') {
    return (
      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
        style={{
          width: '100%',
          maxWidth: 560,
          margin: '0 auto',
        }}
      >
        <div style={{
          background: 'rgba(255,255,255,0.02)',
          border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 28,
          padding: '48px 40px',
          position: 'relative',
          overflow: 'hidden',
        }}>
          {/* Animated ambient glow */}
          <motion.div
            animate={{
              opacity: [0.2, 0.4, 0.2],
              scale: [1, 1.15, 1],
            }}
            transition={{ duration: 3, repeat: Infinity, ease: 'easeInOut' }}
            style={{
              position: 'absolute', top: -80, left: '50%', transform: 'translateX(-50%)',
              width: 300, height: 300,
              background: 'radial-gradient(circle, rgba(99,102,241,0.2), transparent 70%)',
              borderRadius: '50%', filter: 'blur(60px)', pointerEvents: 'none',
            }}
          />

          <div style={{ textAlign: 'center', marginBottom: 40, position: 'relative', zIndex: 1 }}>
            <motion.div
              animate={{ rotate: 360 }}
              transition={{ duration: 8, repeat: Infinity, ease: 'linear' }}
              style={{
                width: 56, height: 56, borderRadius: 18, margin: '0 auto 20px',
                background: 'linear-gradient(135deg, #6366F1, #10B981)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                boxShadow: '0 8px 32px rgba(99,102,241,0.4)',
              }}
            >
              <Search size={28} color="white" />
            </motion.div>
            <h2 style={{ fontSize: 22, fontWeight: 800, color: 'white', margin: 0, letterSpacing: '-0.02em' }}>
              Discovering opportunities...
            </h2>
            <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.4)', marginTop: 8 }}>
              This usually takes 30–60 seconds
            </p>
          </div>

          {/* Step indicators */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, position: 'relative', zIndex: 1 }}>
            {scanSteps.map((step, i) => (
              <motion.div
                key={i}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: i * 0.1 }}
                style={{
                  display: 'flex', alignItems: 'center', gap: 14,
                  padding: '14px 18px', borderRadius: 14,
                  background: step.status === 'active'
                    ? 'rgba(99,102,241,0.08)'
                    : step.status === 'done'
                      ? 'rgba(16,185,129,0.06)'
                      : 'transparent',
                  border: step.status === 'active'
                    ? '1px solid rgba(99,102,241,0.2)'
                    : '1px solid transparent',
                  transition: 'all 0.3s ease',
                }}
              >
                {step.status === 'done' && (
                  <CheckCircle2 size={20} color="#10B981" style={{ flexShrink: 0 }} />
                )}
                {step.status === 'active' && (
                  <motion.div
                    animate={{ rotate: 360 }}
                    transition={{ duration: 1.5, repeat: Infinity, ease: 'linear' }}
                    style={{ flexShrink: 0 }}
                  >
                    <Loader2 size={20} color="#818CF8" />
                  </motion.div>
                )}
                {step.status === 'pending' && (
                  <Circle size={20} color="rgba(255,255,255,0.15)" style={{ flexShrink: 0 }} />
                )}
                <span style={{
                  fontSize: 15, fontWeight: step.status === 'active' ? 600 : 500,
                  color: step.status === 'done'
                    ? '#10B981'
                    : step.status === 'active'
                      ? 'white'
                      : 'rgba(255,255,255,0.3)',
                  transition: 'color 0.3s',
                }}>
                  {step.label}
                </span>
              </motion.div>
            ))}
          </div>

          {error && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              style={{
                marginTop: 24, padding: '14px 18px', borderRadius: 14,
                background: 'rgba(239,68,68,0.08)', border: '1px solid rgba(239,68,68,0.2)',
                color: '#F87171', fontSize: 14,
              }}
            >
              ⚠️ {error}
            </motion.div>
          )}
        </div>
      </motion.div>
    );
  }

  // ── RESULTS PHASE ──
  return (
    <motion.div
      initial={{ opacity: 0, y: 30 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
      style={{
        width: '100%',
        maxWidth: 680,
        margin: '0 auto',
      }}
    >
      <div style={{
        background: 'linear-gradient(135deg, rgba(16,185,129,0.06), rgba(99,102,241,0.04))',
        border: '1px solid rgba(16,185,129,0.15)',
        borderRadius: 28,
        padding: '48px 40px',
        position: 'relative',
        overflow: 'hidden',
      }}>
        {/* Success glow */}
        <div style={{
          position: 'absolute', top: -50, right: -50, width: 200, height: 200,
          background: 'radial-gradient(circle, rgba(16,185,129,0.15), transparent 70%)',
          borderRadius: '50%', filter: 'blur(40px)', pointerEvents: 'none',
        }} />

        <div style={{ textAlign: 'center', marginBottom: 32, position: 'relative', zIndex: 1 }}>
          <motion.div
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            transition={{ type: 'spring', stiffness: 300, damping: 20, delay: 0.2 }}
            style={{
              width: 64, height: 64, borderRadius: 20, margin: '0 auto 20px',
              background: 'linear-gradient(135deg, #10B981, #059669)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              boxShadow: '0 8px 32px rgba(16,185,129,0.4)',
            }}
          >
            <CheckCircle2 size={32} color="white" />
          </motion.div>
          <h2 style={{ fontSize: 28, fontWeight: 800, color: 'white', margin: 0, letterSpacing: '-0.03em' }}>
            {scanResult ? `${scanResult.total_saved} opportunities found` : 'Scan complete'}
          </h2>
          <p style={{ fontSize: 15, color: 'rgba(255,255,255,0.5)', marginTop: 8 }}>
            {scanResult
              ? `Analyzed ${scanResult.total_found} prospects, qualified ${scanResult.total_qualified}`
              : 'Results are ready in your CRM'}
          </p>
        </div>

        {/* Stats summary */}
        {scanResult && (
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12,
            marginBottom: 32, position: 'relative', zIndex: 1,
          }}>
            {[
              { label: 'Found', value: scanResult.total_found, icon: Search },
              { label: 'Qualified', value: scanResult.total_qualified, icon: Target },
              { label: 'Saved to CRM', value: scanResult.total_saved, icon: Users },
            ].map((stat) => (
              <div key={stat.label} style={{
                padding: '16px 12px', borderRadius: 14, textAlign: 'center',
                background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.06)',
              }}>
                <stat.icon size={18} color="rgba(255,255,255,0.4)" style={{ marginBottom: 6 }} />
                <div style={{ fontSize: 28, fontWeight: 800, color: 'white' }}>{stat.value}</div>
                <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.4)', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                  {stat.label}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Top leads preview */}
        {scanResult && scanResult.leads.length > 0 && (
          <div style={{ marginBottom: 32, position: 'relative', zIndex: 1 }}>
            <h3 style={{ fontSize: 13, fontWeight: 700, color: 'rgba(255,255,255,0.5)', marginBottom: 12, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
              Top Prospects
            </h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {scanResult.leads.slice(0, 5).map((lead, i) => (
                <motion.div
                  key={i}
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: 0.3 + i * 0.08 }}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 14,
                    padding: '12px 16px', borderRadius: 12,
                    background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.06)',
                  }}
                >
                  <div style={{
                    width: 36, height: 36, borderRadius: '50%',
                    background: 'linear-gradient(135deg, #6366F1, #10B981)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    color: 'white', fontSize: 13, fontWeight: 800, flexShrink: 0,
                  }}>
                    {lead.name.charAt(0)}
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 14, fontWeight: 700, color: 'white', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {lead.name}
                    </div>
                    <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.4)' }}>
                      {lead.role} at {lead.company}
                    </div>
                  </div>
                  {lead.score !== undefined && lead.score > 0 && (
                    <div style={{
                      padding: '4px 10px', borderRadius: 8, fontSize: 12, fontWeight: 700,
                      background: lead.score >= 70 ? 'rgba(16,185,129,0.12)' : 'rgba(245,158,11,0.12)',
                      color: lead.score >= 70 ? '#10B981' : '#F59E0B',
                    }}>
                      {lead.score}%
                    </div>
                  )}
                </motion.div>
              ))}
            </div>
          </div>
        )}

        {/* CTA */}
        <div style={{ display: 'flex', gap: 12, position: 'relative', zIndex: 1 }}>
          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            onClick={() => {
              onComplete();
              if (onNavigate) onNavigate('crm');
            }}
            style={{
              flex: 1, padding: '16px 0', borderRadius: 16, border: 'none',
              background: 'linear-gradient(135deg, #10B981, #059669)',
              color: 'white', fontSize: 16, fontWeight: 800, cursor: 'pointer',
              display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10,
              boxShadow: '0 8px 32px rgba(16,185,129,0.3)',
            }}
          >
            View in CRM
            <ChevronRight size={18} />
          </motion.button>
          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            onClick={onComplete}
            style={{
              padding: '16px 28px', borderRadius: 16,
              background: 'rgba(255,255,255,0.05)',
              border: '1px solid rgba(255,255,255,0.1)',
              color: 'white', fontSize: 15, fontWeight: 600, cursor: 'pointer',
            }}
          >
            Back to Dashboard
          </motion.button>
        </div>
      </div>
    </motion.div>
  );
};

export default OpportunityDiscovery;
