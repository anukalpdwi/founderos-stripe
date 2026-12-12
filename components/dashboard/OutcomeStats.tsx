import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { Search, Mail, Edit, Clock, TrendingUp, Target, Users, BarChart, ArrowUpRight } from 'lucide-react';

interface Metric {
  label: string;
  value: number | string;
  delta: string | null;
  suffix: string | null;
  icon: string;
}

interface OutcomeStatsProps {}

const ICONS: Record<string, any> = {
  search: Search,
  mail: Mail,
  edit: Edit,
  clock: Clock,
  'trending-up': TrendingUp,
  target: Target,
  users: Users,
  'bar-chart': BarChart,
};

const CARD_THEMES: Record<string, { icon: string; glow: string; bar: string }> = {
  search: {
    icon: 'text-violet-400 bg-violet-500/10 border-violet-500/20',
    glow: 'from-violet-500/[0.08] via-transparent to-transparent',
    bar: 'bg-violet-400/70',
  },
  mail: {
    icon: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
    glow: 'from-emerald-500/[0.08] via-transparent to-transparent',
    bar: 'bg-emerald-400/70',
  },
  edit: {
    icon: 'text-sky-400 bg-sky-500/10 border-sky-500/20',
    glow: 'from-sky-500/[0.08] via-transparent to-transparent',
    bar: 'bg-sky-400/70',
  },
  clock: {
    icon: 'text-amber-400 bg-amber-500/10 border-amber-500/20',
    glow: 'from-amber-500/[0.08] via-transparent to-transparent',
    bar: 'bg-amber-400/70',
  },
};

const OutcomeStats: React.FC<OutcomeStatsProps> = () => {
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch('http://localhost:8000/api/v1/dashboard/stats', {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.ok) {
          const data = await res.json();
          setMetrics(data.metrics || []);
        }
      } catch (err) {
        console.error('Failed to fetch dashboard stats:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchStats();
  }, []);

  if (loading) {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[1, 2, 3, 4].map(i => (
          <div key={i} className="h-32 bg-white/[0.03] animate-pulse rounded-2xl border border-white/[0.06]" />
        ))}
      </div>
    );
  }

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-zinc-400">
          Outcome Metrics
        </h2>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {metrics.map((stat, i) => {
          const IconComponent = ICONS[stat.icon] || Target;
          const theme = CARD_THEMES[stat.icon] || CARD_THEMES.search;

          return (
            <motion.div
              key={stat.label}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, delay: i * 0.04 }}
              className="group relative rounded-2xl border border-slate-200 bg-white p-5 flex flex-col justify-between gap-4 hover:border-indigo-200 dark:border-white/[0.08] dark:bg-[#111114]/90 dark:hover:border-white/[0.16] transition-all overflow-hidden shadow-[0_6px_20px_-10px_rgba(15,23,42,0.08)]"
            >
              {/* Subtle corner ambient tint */}
              <div className={`pointer-events-none absolute inset-0 bg-gradient-to-br ${theme.glow} opacity-60 group-hover:opacity-100 transition-opacity`} />

              {/* Top specular hairline */}
              <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-white/15 to-transparent" />

              <div className="relative z-10 flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold text-slate-500 dark:text-zinc-400 uppercase tracking-[0.08em] truncate">
                  {stat.label}
                </span>
                <div className={`w-8 h-8 rounded-xl border flex items-center justify-center shrink-0 ${theme.icon}`}>
                  <IconComponent size={15} />
                </div>
              </div>

              <div className="relative z-10 space-y-1.5">
                <div className="text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white tabular-nums leading-none">
                  {stat.value}
                </div>
                <div className="min-h-[18px] flex items-center gap-1.5 text-xs">
                  {stat.delta && (
                    <span className="inline-flex items-center gap-0.5 text-emerald-400 font-semibold bg-emerald-500/10 px-1.5 py-0.5 rounded-md">
                      <ArrowUpRight size={11} />
                      {stat.delta}
                    </span>
                  )}
                  {stat.suffix ? (
                    <span className="text-slate-500 dark:text-zinc-400 truncate">{stat.suffix}</span>
                  ) : (
                    <span className="text-slate-400 dark:text-zinc-500">this week</span>
                  )}
                </div>
              </div>
            </motion.div>
          );
        })}
      </div>
    </section>
  );
};

export default OutcomeStats;
