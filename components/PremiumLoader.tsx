import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';

interface PremiumLoaderProps {
  /** 
   * The current status sent from the backend stream.
   * If provided and changing, we show this. If static, we cycle smart phrases.
   */
  status?: string;
  theme?: 'dark' | 'light';
}

const SMART_PHRASES = [
  "Searching for the best leads...",
  "Reading company websites...",
  "Extracting contact details...",
  "Double checking profiles...",
  "Verifying email addresses...",
  "Writing personalized outreach...",
  "Almost there, putting it together..."
];

const PremiumLoader: React.FC<PremiumLoaderProps> = ({ status, theme = 'dark' }) => {
  const [phraseIndex, setPhraseIndex] = useState(0);
  const [displayStatus, setDisplayStatus] = useState(status || SMART_PHRASES[0]);

  // If the backend passes a specific status, use it initially or reset the cycle.
  // We use a timeout to cycle phrases if it stalls.
  useEffect(() => {
    if (status) {
      setDisplayStatus(status);
      setPhraseIndex(0); // Reset cycle when a fresh status comes in
    }
  }, [status]);

  // Cycle phrases every 3.5 seconds if the status hasn't moved on
  useEffect(() => {
    const interval = setInterval(() => {
      setPhraseIndex((prev) => {
        const next = (prev + 1) % SMART_PHRASES.length;
        // Only update display status if we're not actively receiving a NEW status from backend
        setDisplayStatus(SMART_PHRASES[next]);
        return next;
      });
    }, 3500);

    return () => clearInterval(interval);
  }, []);

  const isDark = theme === 'dark';

  return (
    <div className="flex items-start gap-4 mt-2 mb-4">
      {/* ─── Glowing Orb / Spinner ─── */}
      <div className="relative flex items-center justify-center flex-shrink-0 w-12 h-12">
        {/* Background glow pulse */}
        <motion.div
          animate={{
            scale: [1, 1.2, 1],
            opacity: [0.3, 0.6, 0.3],
          }}
          transition={{
            duration: 2,
            repeat: Infinity,
            ease: "easeInOut"
          }}
          className={`absolute inset-0 rounded-full blur-md ${
            isDark ? 'bg-emerald-500/30' : 'bg-emerald-400/40'
          }`}
        />

        {/* Outer dashed spinning ring */}
        <motion.div
          animate={{ rotate: 360 }}
          transition={{ duration: 8, repeat: Infinity, ease: "linear" }}
          className="absolute inset-0 rounded-full border border-dashed border-emerald-500/50"
          style={{ width: '100%', height: '100%' }}
        />

        {/* Inner solid spinning ring (reverse) */}
        <motion.div
          animate={{ rotate: -360 }}
          transition={{ duration: 4, repeat: Infinity, ease: "linear" }}
          className="absolute inset-[4px] rounded-full border-2 border-transparent border-t-cyan-400 border-l-emerald-400 opacity-80"
        />

        {/* Center core */}
        <motion.div 
          animate={{ scale: [0.85, 1, 0.85] }}
          transition={{ duration: 1.5, repeat: Infinity, ease: "easeInOut" }}
          className="absolute inset-[12px] bg-gradient-to-br from-emerald-400 to-cyan-500 rounded-full shadow-[0_0_10px_rgba(16,185,129,0.8)]"
        />
      </div>

      {/* ─── Dynamic Text CYCLER ─── */}
      <div className="flex flex-col justify-center py-1">
        <AnimatePresence mode="wait">
          <motion.div
            key={displayStatus}
            initial={{ opacity: 0, y: 5, filter: "blur(4px)" }}
            animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
            exit={{ opacity: 0, y: -5, filter: "blur(4px)" }}
            transition={{ duration: 0.3 }}
            className={`font-semibold text-[15px] tracking-wide font-heading ${
              isDark ? 'text-transparent bg-clip-text bg-gradient-to-r from-emerald-400 to-cyan-400' : 'text-emerald-600'
            }`}
          >
            {displayStatus}
          </motion.div>
        </AnimatePresence>
        <div className={`text-xs mt-1 opacity-60 font-medium tracking-wide flex items-center gap-1 ${isDark ? 'text-emerald-100' : 'text-gray-500'}`}>
          <motion.span
            animate={{ opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 1.5, repeat: Infinity }}
            className="inline-block w-1.5 h-1.5 rounded-full bg-current"
          />
          Orchestrating AI Agents
        </div>
      </div>
    </div>
  );
};

export default PremiumLoader;
