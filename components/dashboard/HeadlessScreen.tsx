import React, { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Terminal, Cpu, Activity, Zap, Server, Shield,
  GitBranch, Database, Globe, Lock
} from 'lucide-react';

// Types
interface AgentProcess {
  id: string;
  name: string;
  type: 'scraper' | 'analyzer' | 'poster' | 'watcher';
  status: 'running' | 'idle' | 'error' | 'sleeping';
  uptime: string;
  logs: string[];
}

const MOCK_PROCESSES: AgentProcess[] = [
  { id: '1', name: 'Market Watcher', type: 'watcher', status: 'running', uptime: '4d 12h', logs: [] },
  { id: '2', name: 'Lead Scraper (Apollo)', type: 'scraper', status: 'running', uptime: '1h 45m', logs: [] },
  { id: '3', name: 'Content Engine', type: 'analyzer', status: 'idle', uptime: '12m', logs: [] },
  { id: '4', name: 'LinkedIn Poster', type: 'poster', status: 'sleeping', uptime: '6h 20m', logs: [] },
];

const TERMINAL_LOGS = [
  "[System] Initializing Neural Core v2.4...",
  "[Watcher] Scanning Reddit r/SaaS for keywords...",
  "[Watcher] Found 3 potential leads in thread 'Best AI tools for 2024'",
  "[Scraper] Connecting to Apollo API...",
  "[Scraper] Enriched 5 profiles. Data saved to DB.",
  "[System] Memory usage at 45%. Optimizing...",
  "[Analyzer] Sentiment analysis complete. Score: 0.87 (Positive)",
  "[Poster] Scheduled post for 10:00 AM EST.",
  "[System] Heartbeat signal received.",
];

const HeadlessScreen: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'terminal' | 'network'>('terminal');
  const [logs, setLogs] = useState<string[]>(TERMINAL_LOGS.slice(0, 3));
  const logEndRef = useRef<HTMLDivElement>(null);

  // Simulate streaming logs
  useEffect(() => {
    const interval = setInterval(() => {
      const randomLog = TERMINAL_LOGS[Math.floor(Math.random() * TERMINAL_LOGS.length)];
      setLogs(prev => [...prev.slice(-19), `[${new Date().toLocaleTimeString()}] ${randomLog}`]);
    }, 2500);
    return () => clearInterval(interval);
  }, []);

  // Auto-scroll terminal
  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [logs]);

  return (
    <div className="h-full flex flex-col overflow-hidden bg-grid-pattern relative">
      <div className="absolute inset-0 bg-background/90 z-[-1]" />

      {/* Header */}
      <div className="flex items-center justify-between px-8 py-6 border-b border-white/10 glass-header">
        <div>
          <h1 className="text-2xl font-bold font-['Plus_Jakarta_Sans'] flex items-center gap-3">
            <Cpu className="text-emerald-400 animate-pulse" />
            <span className="text-white">Headless Automations</span>
          </h1>
          <p className="text-muted-foreground text-sm mt-1 flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            Neural Core Online • 4 Active Processes
          </p>
        </div>
        
        <div className="flex gap-2">
           <button 
             onClick={() => setActiveTab('terminal')}
             className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${activeTab === 'terminal' ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : 'text-muted-foreground hover:bg-white/5'}`}
           >
             <Terminal size={16} className="inline mr-2" /> Live Console
           </button>
           <button 
             onClick={() => setActiveTab('network')}
             className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${activeTab === 'network' ? 'bg-purple-500/10 text-purple-400 border border-purple-500/20' : 'text-muted-foreground hover:bg-white/5'}`}
           >
             <Activity size={16} className="inline mr-2" /> Neural Network
           </button>
        </div>
      </div>

      <div className="flex-1 p-8 grid grid-cols-12 gap-6 overflow-hidden">
        
        {/* Left Column: Active Processes */}
        <div className="col-span-4 flex flex-col gap-4 overflow-y-auto pr-2">
            <h2 className="text-xs font-bold text-muted-foreground uppercase tracking-wider mb-2">Active Agents</h2>
            {MOCK_PROCESSES.map((proc, i) => (
              <motion.div 
                key={proc.id}
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: i * 0.1 }}
                className="group relative p-4 rounded-xl border border-white/5 bg-white/5 hover:bg-white/10 transition-all cursor-pointer overflow-hidden"
              >
                  <div className="absolute inset-0 bg-gradient-to-r from-emerald-500/10 to-transparent opacity-0 group-hover:opacity-100 transition-opacity" />
                  <div className="flex justify-between items-start relative z-10">
                    <div className="flex items-center gap-3">
                        <div className={`p-2 rounded-lg ${
                            proc.status === 'running' ? 'bg-emerald-500/20 text-emerald-400' : 
                            proc.status === 'error' ? 'bg-red-500/20 text-red-400' :
                            'bg-gray-500/20 text-gray-400'
                        }`}>
                            {proc.type === 'scraper' && <Globe size={18} />}
                            {proc.type === 'analyzer' && <Cpu size={18} />}
                            {proc.type === 'watcher' && <EyeIcon size={18} />}
                            {proc.type === 'poster' && <Zap size={18} />}
                        </div>
                        <div>
                            <h3 className="font-semibold text-sm text-white">{proc.name}</h3>
                            <div className="flex items-center gap-2 mt-1">
                                <span className={`text-[10px] uppercase font-bold px-1.5 py-0.5 rounded ${
                                    proc.status === 'running' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-white/5 text-muted-foreground'
                                }`}>
                                    {proc.status}
                                </span>
                                <span className="text-xs text-muted-foreground">{proc.uptime}</span>
                            </div>
                        </div>
                    </div>
                    {proc.status === 'running' && (
                        <div className="flex items-center gap-1">
                             <span className="w-1 h-1 bg-emerald-400 rounded-full animate-bounce" style={{ animationDelay: '0s' }} />
                             <span className="w-1 h-1 bg-emerald-400 rounded-full animate-bounce" style={{ animationDelay: '0.2s' }} />
                             <span className="w-1 h-1 bg-emerald-400 rounded-full animate-bounce" style={{ animationDelay: '0.4s' }} />
                        </div>
                    )}
                  </div>
              </motion.div>
            ))}

            <div className="mt-4 p-4 rounded-xl border border-white/5 bg-black/20">
                <div className="flex justify-between text-sm mb-2">
                    <span className="text-muted-foreground">CPU Usage</span>
                    <span className="text-emerald-400 font-mono">32%</span>
                </div>
                <div className="h-1.5 bg-white/10 rounded-full overflow-hidden">
                    <motion.div 
                        initial={{ width: 0 }}
                        animate={{ width: '32%' }}
                        className="h-full bg-emerald-500 rounded-full"
                    />
                </div>
                
                <div className="flex justify-between text-sm mt-4 mb-2">
                    <span className="text-muted-foreground">Memory</span>
                    <span className="text-purple-400 font-mono">1.2GB</span>
                </div>
                 <div className="h-1.5 bg-white/10 rounded-full overflow-hidden">
                    <motion.div 
                         initial={{ width: 0 }}
                         animate={{ width: '45%' }}
                        className="h-full bg-purple-500 rounded-full"
                    />
                </div>
            </div>
        </div>

        {/* Right Column: Terminal / Visualizer */}
        <div className="col-span-8 h-full flex flex-col">
            <div className="flex-1 terminal-window rounded-xl overflow-hidden relative flex flex-col">
                {/* Terminal Header */}
                <div className="h-8 bg-white/5 border-b border-white/5 flex items-center px-4 gap-2">
                    <div className="w-3 h-3 rounded-full bg-red-500/50" />
                    <div className="w-3 h-3 rounded-full bg-yellow-500/50" />
                    <div className="w-3 h-3 rounded-full bg-green-500/50" />
                    <div className="ml-4 text-[10px] text-muted-foreground font-mono">founder_os@core:~/agents/active --watch</div>
                </div>

                {/* Content */}
                <div className="flex-1 p-4 font-mono text-sm overflow-y-auto custom-scrollbar relative">
                    <div className="scanline absolute inset-0 pointer-events-none z-10 opacity-20" />
                    
                    {activeTab === 'terminal' ? (
                        <div className="space-y-1 relative z-0">
                            {logs.map((log, i) => (
                                <motion.div 
                                    key={i}
                                    initial={{ opacity: 0, x: -10 }}
                                    animate={{ opacity: 1, x: 0 }}
                                    className="text-emerald-500/80"
                                >
                                    <span className="text-white/30 mr-2">$</span>
                                    {log}
                                </motion.div>
                            ))}
                            <div ref={logEndRef} />
                            
                            <motion.div 
                                animate={{ opacity: [0, 1, 0] }}
                                transition={{ repeat: Infinity, duration: 0.8 }}
                                className="inline-block w-2.5 h-4 bg-emerald-500 align-middle ml-1" 
                            />
                        </div>
                    ) : (
                        <div className="h-full flex items-center justify-center text-muted-foreground">
                            <div className="text-center">
                                <Activity size={48} className="mx-auto mb-4 opacity-20 animate-pulse" />
                                <p>Neural Network Visualization</p>
                                <p className="text-xs opacity-50">(3D Render Mode: Active)</p>
                            </div>
                        </div>
                    )}
                </div>
            </div>
        </div>

      </div>
    </div>
  );
};

// Helper Icon
const EyeIcon = ({ size }: { size: number }) => (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z" />
        <circle cx="12" cy="12" r="3" />
    </svg>
);

export default HeadlessScreen;
