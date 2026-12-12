import React, { useState, useEffect, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { AlertCircle, ArrowUpRight, Zap, ChevronDown, ChevronUp, Sparkles, Clock } from 'lucide-react';

interface BriefItem {
  signal_type: string;
  priority: number;
  headline: string;
  subtext: string;
  cta_label: string;
  cta_prompt: string;
}

interface GroupedBriefItem extends BriefItem {
  count: number;
}

interface MorningBriefProps {
  onSuggestPrompt: (prompt: string) => void;
}

/**
 * Sanitize backend strings that may contain literal "None" when a prospect name is missing.
 */
function cleanSignalText(text: string): string {
  if (!text) return '';
  return text
    .replace(/\bStale Deal:\s*None\b/gi, 'Pending Outreach Draft')
    .replace(/\bemail to None\b/gi, 'approved email')
    .replace(/\bto None\b/gi, 'to prospect')
    .replace(/:\s*None\b/gi, '');
}

const MorningBrief: React.FC<MorningBriefProps> = ({ onSuggestPrompt }) => {
  const [items, setItems] = useState<BriefItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const fetchBrief = async () => {
      try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch('http://localhost:8000/api/v1/dashboard/brief', {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.ok) {
          const data = await res.json();
          setItems(data.items || []);
        }
      } catch (err) {
        console.error('Failed to fetch morning brief:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchBrief();

    const interval = setInterval(fetchBrief, 300000);
    return () => clearInterval(interval);
  }, []);

  // Deduplicate identical headlines/signal groups so the user never sees 5 identical cards
  const groupedItems = useMemo<GroupedBriefItem[]>(() => {
    const map = new Map<string, GroupedBriefItem>();
    for (const raw of items) {
      const headline = cleanSignalText(raw.headline);
      const subtext = cleanSignalText(raw.subtext);
      const key = `${raw.signal_type}::${headline}`;
      const existing = map.get(key);
      if (existing) {
        existing.count += 1;
        if (raw.priority > existing.priority) existing.priority = raw.priority;
      } else {
        map.set(key, {
          ...raw,
          headline,
          subtext,
          count: 1,
        });
      }
    }
    return Array.from(map.values()).sort((a, b) => b.priority - a.priority);
  }, [items]);

  const visibleItems = expanded ? groupedItems : groupedItems.slice(0, 3);
  const hasMore = groupedItems.length > 3;

  if (loading) {
    return (
      <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-4 flex items-center gap-4 animate-pulse">
        <div className="w-8 h-8 rounded-lg bg-white/10 shrink-0" />
        <div className="flex-1 space-y-2">
          <div className="h-3.5 bg-white/10 rounded w-1/4" />
          <div className="h-3 bg-white/5 rounded w-1/2" />
        </div>
      </div>
    );
  }

  if (groupedItems.length === 0) {
    return (
      <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 dark:border-emerald-500/20 dark:bg-emerald-500/[0.04] px-5 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3.5">
          <div className="w-9 h-9 rounded-xl bg-emerald-100 border border-emerald-200 dark:bg-emerald-500/15 dark:border-emerald-500/20 flex items-center justify-center text-emerald-600 dark:text-emerald-400 shrink-0">
            <Zap size={17} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">All clear — Jarvis is monitoring</h3>
              <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400 font-semibold uppercase tracking-wider">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                Live
              </span>
            </div>
            <p className="text-xs text-slate-600 dark:text-zinc-400 mt-0.5">No urgent pipeline or outreach signals need your attention right now.</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <section className="space-y-3">
      {/* Compact Section Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-zinc-400">
            Jarvis Priorities
          </h2>
          <span className="inline-flex items-center gap-1.5 text-[10px] px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 dark:bg-violet-500/10 dark:text-violet-300 dark:border-violet-500/20 font-semibold">
            <span className="w-1.5 h-1.5 rounded-full bg-violet-400 animate-pulse" />
            {items.length} {items.length === 1 ? 'signal' : 'signals'}
          </span>
        </div>

        {hasMore && (
          <button
            onClick={() => setExpanded(!expanded)}
            className="text-xs font-medium text-slate-500 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-white flex items-center gap-1 transition-colors cursor-pointer bg-transparent border-none"
          >
            {expanded ? (
              <>Show less <ChevronUp size={13} /></>
            ) : (
              <>View all {groupedItems.length} groups <ChevronDown size={13} /></>
            )}
          </button>
        )}
      </div>

      {/* Sleek Stacked Signal List */}
      <div className="rounded-2xl border border-slate-200 bg-white dark:border-white/[0.08] dark:bg-[#111114]/90 backdrop-blur-xl divide-y divide-slate-100 dark:divide-white/[0.06] overflow-hidden shadow-[0_6px_20px_-10px_rgba(15,23,42,0.08)]">
        <AnimatePresence initial={false}>
          {visibleItems.map((item, i) => {
            const isCritical = item.priority >= 100;
            const isStale = item.signal_type === 'stale_pipeline';
            const accentBar = isCritical
              ? 'bg-amber-400'
              : isStale
              ? 'bg-violet-400'
              : 'bg-emerald-400';
            const iconBg = isCritical
              ? 'bg-amber-500/10 text-amber-400 border-amber-500/20'
              : isStale
              ? 'bg-violet-500/10 text-violet-300 border-violet-500/20'
              : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20';

            const Icon = isCritical ? AlertCircle : isStale ? Clock : Sparkles;

            return (
              <motion.div
                key={`${item.signal_type}-${item.headline}-${i}`}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2, delay: i * 0.04 }}
                className="group relative flex items-center justify-between gap-4 px-5 py-4 hover:bg-slate-50 dark:hover:bg-white/[0.03] transition-colors"
              >
                {/* Left 2.5px status indicator */}
                <div className={`absolute left-0 top-3 bottom-3 w-[3px] rounded-r-full ${accentBar} opacity-80 group-hover:opacity-100 transition-opacity`} />

                <div className="flex items-center gap-3.5 min-w-0 flex-1 pl-1">
                  <div className={`w-9 h-9 rounded-xl border flex items-center justify-center shrink-0 ${iconBg}`}>
                    <Icon size={16} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-semibold text-slate-900 dark:text-white truncate">
                        {item.headline}
                      </h3>
                      {item.count > 1 && (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 border border-indigo-200 dark:bg-violet-500/15 dark:text-violet-300 dark:border-violet-500/20 shrink-0 tabular-nums">
                          ×{item.count}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 dark:text-zinc-400 truncate mt-0.5">
                      {item.subtext}
                    </p>
                  </div>
                </div>

                <button
                  onClick={() => onSuggestPrompt(item.cta_prompt)}
                  className="shrink-0 px-4 py-2 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 dark:text-zinc-950 dark:bg-white dark:hover:bg-zinc-200 transition-all flex items-center gap-1.5 cursor-pointer border-none shadow-sm"
                >
                  {item.cta_label}
                  <ArrowUpRight size={13} className="group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform" />
                </button>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </section>
  );
};

export default MorningBrief;
