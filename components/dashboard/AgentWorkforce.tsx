import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { Target, Megaphone, TrendingUp, Settings, BarChart, Users, Lock, ArrowUpRight } from 'lucide-react';

interface Agent {
  id: string;
  name: string;
  icon: string;
  status: 'active' | 'locked';
  lock_message: string | null;
  metrics_when_active: string[];
}

interface AgentWorkforceProps {
  onNavigate?: (screen: string) => void;
}

const ICONS: Record<string, any> = {
  target: Target,
  megaphone: Megaphone,
  'trending-up': TrendingUp,
  settings: Settings,
  'bar-chart': BarChart,
  users: Users,
};

const AGENT_ROUTES: Record<string, string> = {
  lead_gen: 'crm',
  sales: 'outreach',
  marketing: 'agents',
  community: 'agents',
  investor: 'agents',
  ops: 'agents',
  analytics: 'insights',
};

const AgentWorkforce: React.FC<AgentWorkforceProps> = ({ onNavigate }) => {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchAgents = async () => {
      try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch('http://localhost:8000/api/v1/dashboard/agents', {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.ok) {
          const data = await res.json();
          setAgents(data.agents || []);
        }
      } catch (err) {
        console.error('Failed to fetch agents:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchAgents();
  }, []);

  if (loading) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {[1, 2].map(i => (
          <div key={i} className="h-36 bg-white/[0.03] animate-pulse rounded-2xl border border-white/[0.06]" />
        ))}
      </div>
    );
  }

  const activeAgents = agents.filter(a => a.status === 'active');
  const lockedAgents = agents.filter(a => a.status === 'locked');

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-zinc-400">
            Active AI Workforce
          </h2>
          <span className="text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded-full tabular-nums">
            {activeAgents.length} online
          </span>
        </div>

        <button
          onClick={() => onNavigate?.('agents')}
          className="text-xs font-medium text-slate-500 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-white flex items-center gap-1 transition-colors cursor-pointer bg-transparent border-none"
        >
          All agents <ArrowUpRight size={13} />
        </button>
      </div>

      {/* Active Agent Cards — Spacious & Interactive */}
      <div className={`grid grid-cols-1 ${activeAgents.length >= 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'} gap-4`}>
        {activeAgents.map((agent, i) => {
          const IconComponent = ICONS[agent.icon] || Target;
          const targetScreen = AGENT_ROUTES[agent.id] || 'agents';

          return (
            <motion.div
              key={agent.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, delay: i * 0.05 }}
              onClick={() => onNavigate?.(targetScreen)}
              className="group relative rounded-2xl border border-slate-200 bg-white p-5 flex flex-col justify-between gap-4 hover:border-emerald-300 hover:bg-emerald-50/20 dark:border-white/[0.08] dark:bg-[#111114]/90 dark:hover:border-emerald-500/35 dark:hover:bg-[#141418] cursor-pointer transition-all overflow-hidden shadow-[0_6px_20px_-10px_rgba(15,23,42,0.08)]"
            >
              {/* Subtle emerald top glow on hover */}
              <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-emerald-400/40 to-transparent opacity-0 group-hover:opacity-100 transition-opacity" />

              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3.5 min-w-0">
                  <div className="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center justify-center shrink-0 group-hover:bg-emerald-500/15 transition-colors">
                    <IconComponent size={18} />
                  </div>
                  <div className="min-w-0">
                    <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white truncate">{agent.name}</h3>
                    <div className="flex items-center gap-1.5 mt-0.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                      <span className="text-[11px] font-medium text-emerald-600 dark:text-emerald-400/90">Running autonomously</span>
                    </div>
                  </div>
                </div>

                <div className="w-8 h-8 rounded-lg bg-slate-50 group-hover:bg-emerald-50 border border-slate-200 group-hover:border-emerald-200 flex items-center justify-center text-slate-400 group-hover:text-emerald-600 dark:bg-white/[0.04] dark:group-hover:bg-emerald-500/15 dark:border-white/[0.06] dark:group-hover:border-emerald-500/30 dark:text-zinc-400 dark:group-hover:text-emerald-300 transition-all shrink-0">
                  <ArrowUpRight size={15} />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-slate-100 dark:border-white/[0.06]">
                {agent.metrics_when_active.slice(0, 2).map((metric) => (
                  <span
                    key={metric}
                    className="text-xs font-medium text-slate-600 bg-slate-50 border border-slate-200 dark:text-zinc-300 dark:bg-white/[0.04] dark:border-white/[0.06] px-2.5 py-1 rounded-lg"
                  >
                    {metric}
                  </span>
                ))}
              </div>
            </motion.div>
          );
        })}
      </div>

      {/* Collapsed Locked Agents Strip (Zero Dead-Box Clutter) */}
      {lockedAgents.length > 0 && (
        <div className="rounded-xl border border-white/[0.05] bg-white/[0.015] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-zinc-500">
            <Lock size={12} className="text-zinc-500 shrink-0" />
            <span className="font-medium">Unlock as you grow:</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {lockedAgents.map((agent) => (
              <div
                key={agent.id}
                title={agent.lock_message || 'Unlock by advancing stage'}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/[0.03] border border-white/[0.05] text-[11px] text-zinc-400 hover:text-zinc-200 hover:border-white/[0.1] transition-colors"
              >
                <span className="font-medium text-zinc-300">{agent.name.replace(' Agent', '')}</span>
                {agent.lock_message && (
                  <span className="text-zinc-500 hidden sm:inline">· {agent.lock_message}</span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
};

export default AgentWorkforce;
