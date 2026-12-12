import React from 'react';
import { motion } from 'framer-motion';
import {
  DollarSign, Megaphone, UserPlus, Settings2, MoreVertical, Play, Target
} from 'lucide-react';

interface AgentsScreenProps {
  onNavigate?: (screen: string) => void;
}

const AGENTS = [
  { id: 'sales',     name: 'Sales Agent',     desc: 'CRM automation & pipeline', icon: DollarSign,  status: 'active', color: '#10B981' },
  { id: 'lead_gen',  name: 'Lead Agent',      desc: 'Find & verify leads with AI web scraping', icon: Target,    status: 'active', color: '#F43F5E' },
  { id: 'marketing', name: 'Marketing Agent', desc: 'Content creation & schedule', icon: Megaphone,   status: 'active', color: '#8B5CF6' },
  { id: 'ops',       name: 'Ops Agent',       desc: 'Reporting & Integration',   icon: Settings2,   status: 'idle',   color: '#F59E0B' },
];

const AgentsScreen: React.FC<AgentsScreenProps> = ({ onNavigate }) => {

  const handleRunAgent = (agentId: string) => {
    if (agentId === 'lead_gen') {
      // Dispatch event so HomeScreen's Command Center receives the prompt
      window.dispatchEvent(new CustomEvent('jarvis-prefill', { 
        detail: { prompt: 'Find me 3 B2B SaaS founders and generate cold emails for them.' } 
      }));
      // Navigate to Home tab where the Command Center lives
      onNavigate?.('home');
    }
  };

  return (
    <div style={{ maxWidth: 1000, margin: '0 auto' }}>
      <div style={{ marginBottom: 40 }}>
        <h2 style={{ fontSize: 32, fontWeight: 700, letterSpacing: '-0.02em', fontFamily: "'Plus Jakarta Sans', sans-serif" }}>Agents</h2>
        <p style={{ color: 'hsl(var(--muted-foreground))', fontSize: 16 }}>Deploy and manage your specialized AI workforce.</p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 24 }}>
        {AGENTS.map((agent, i) => (
          <motion.div 
            key={agent.id} 
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.1 }}
            className="shadcn-card" 
            style={{ padding: 28, display: 'flex', flexDirection: 'column', height: '100%' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
              <div style={{ 
                width: 52, height: 52, borderRadius: 14, 
                backgroundColor: `${agent.color}15`, 
                border: `1px solid ${agent.color}30`,
                display: 'flex', alignItems: 'center', justifyContent: 'center' 
              }}>
                <agent.icon size={24} color={agent.color} />
              </div>
              <button style={{ color: 'hsl(var(--muted-foreground))', background: 'none', border: 'none', cursor: 'pointer' }}>
                <MoreVertical size={18} />
              </button>
            </div>
            
            <div style={{ flex: 1 }}>
                <h3 style={{ fontSize: 18, fontWeight: 700, marginBottom: 8, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>{agent.name}</h3>
                <p style={{ fontSize: 14, color: 'hsl(var(--muted-foreground))', lineHeight: 1.5 }}>{agent.desc}</p>
            </div>
            
            <div style={{ marginTop: 24, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div className="shadcn-badge"
                    style={{ 
                        backgroundColor: agent.status === 'active' ? 'rgba(16,185,129,0.1)' : 'rgba(255,255,255,0.05)',
                        color: agent.status === 'active' ? '#10B981' : 'hsl(var(--muted-foreground))',
                        border: agent.status === 'active' ? '1px solid rgba(16,185,129,0.2)' : '1px solid var(--border)',
                        padding: '6px 12px', fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.05em'
                    }}>
                    {agent.status}
                </div>
                {agent.id === 'lead_gen' ? (
                  <button 
                    className="shadcn-btn-primary" 
                    style={{ height: 36, fontSize: 13, display: 'flex', alignItems: 'center', gap: 6, padding: '0 16px' }}
                    onClick={() => handleRunAgent(agent.id)}
                  >
                    <Play size={14} /> Run Agent
                  </button>
                ) : (
                  <button className="shadcn-btn-secondary" style={{ height: 36, fontSize: 13 }}>
                      Details
                  </button>
                )}
            </div>
          </motion.div>
        ))}
      </div>
    </div>
  );
};

export default AgentsScreen;
