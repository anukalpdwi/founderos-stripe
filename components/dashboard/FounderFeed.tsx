import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Zap, Mail, Calendar } from 'lucide-react';

interface FounderFeedProps {
  isDark: boolean;
  userId: string;
}

const FounderFeed: React.FC<FounderFeedProps> = ({ isDark, userId }) => {
  const [feed, setFeed] = useState<any[]>([]);

  useEffect(() => {
    fetchFeed();
  }, [userId]);

  const fetchFeed = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/v1/outreach/crm/feed/${userId}`);
      if (!res.ok) return;
      const data = await res.json();
      setFeed(data.feed);
    } catch (err) {
      console.error('Failed to fetch Founder Feed:', err);
    }
  };

  const colors = {
    surface: isDark ? 'bg-[#0E0E12]/90' : 'bg-white/90',
    border: isDark ? 'border-white/[0.08]' : 'border-black/[0.06]',
    textSecondary: isDark ? 'text-white/60' : 'text-slate-500',
    textMuted: isDark ? 'text-white/40' : 'text-slate-400',
  };

  return (
    <div className={`rounded-[24px] border p-6 h-fit ${colors.surface} ${colors.border}`}>
      <div className="flex items-center justify-between mb-6">
        <h3 className="text-lg font-bold flex items-center gap-2">
          <Zap size={18} className="text-emerald-500" />
          Founder Feed
        </h3>
        {feed.length > 0 && <span className="flex h-2 w-2 relative"><span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span><span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span></span>}
      </div>
      
      {feed.length === 0 ? (
        <div className="py-12 flex flex-col items-center justify-center text-center opacity-50">
          <Mail size={32} strokeWidth={1} className="mb-3" />
          <p className="text-sm font-medium">No recent replies</p>
          <p className="text-xs max-w-[200px] mt-1 hidden lg:block">The orchestrator is listening to the inbox.</p>
        </div>
      ) : (
        <div className="relative space-y-6 pl-2">
          <div className={`absolute left-[7px] top-2 bottom-2 w-[2px] ${isDark ? 'bg-white/5' : 'bg-black/5'}`} />
          
          <AnimatePresence>
            {feed.map((event, i) => {
               const analysis = event.context_data?.analysis || {};
               const isMeeting = analysis.category === 'Meeting Request';
               return (
                <motion.div
                  key={event.id}
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: i * 0.1 }}
                  className="relative pl-6"
                >
                  <div className={`absolute left-0 top-1.5 w-4 h-4 rounded-full border-[3px] z-10 ${colors.surface} ${isMeeting ? 'border-amber-500' : 'border-blue-500'}`} />
                  <div className="flex flex-col gap-2">
                    <div className="flex justify-between items-start">
                      <div>
                        <h4 className="text-sm font-bold flex items-center gap-2 flex-wrap">
                          {event.person_name} replied
                          <span className={`text-[10px] px-2 py-0.5 rounded-full uppercase tracking-wider ${isMeeting ? 'bg-amber-500/10 text-amber-500' : 'bg-blue-500/10 text-blue-500'}`}>
                            {analysis.category || "General"}
                          </span>
                        </h4>
                        {event.context_data?.snippet && (
                          <p className={`text-xs mt-1 leading-relaxed ${colors.textSecondary} line-clamp-2 italic`}>"{event.context_data.snippet}"</p>
                        )}
                      </div>
                    </div>
                    
                    {analysis.suggested_action && (
                       <div className={`mt-2 p-3 rounded-lg border text-xs font-medium ${isDark ? 'bg-emerald-500/5 border-emerald-500/20 text-emerald-100' : 'bg-emerald-50 border-emerald-100 text-emerald-800'}`}>
                         <span className="font-bold flex items-center gap-1.5 mb-2">
                           <Zap size={14} className="text-emerald-500" />
                           Jarvis Orchestrator:
                         </span>
                         {analysis.suggested_action}
                         {isMeeting && (
                           <button className="mt-3 w-full py-2 bg-emerald-500 hover:bg-emerald-400 text-white rounded-md font-bold transition-colors shadow-sm flex items-center justify-center gap-2">
                             <Calendar size={14} /> Schedule Follow Up
                           </button>
                         )}
                       </div>
                    )}
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      )}
      <button className="w-full mt-6 py-3 rounded-xl text-sm font-bold border border-dashed transition-all border-emerald-500/30 text-emerald-500 hover:bg-emerald-500/10">View Hub</button>
    </div>
  );
};

export default FounderFeed;
