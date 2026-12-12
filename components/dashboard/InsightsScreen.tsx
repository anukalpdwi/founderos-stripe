import React from 'react';
import { motion } from 'framer-motion';
import { Users, Mail, MessageSquare, Clock, ArrowUp, ArrowDown } from 'lucide-react';

const METRICS = [
  { label: 'Total Leads Generated',   value: '142',   change: '18%', trend: 'up', icon: Users, color: '#10B981' },
  { label: 'Outreach Emails Sent',  value: '1,247',  change: '32%', trend: 'up', icon: Mail, color: '#6366F1' },
  { label: 'Positive Replies', value: '89',    change: '7%',  trend: 'up', icon: MessageSquare, color: '#8B5CF6' },
  { label: 'Hours Saved',   value: '18h',   change: '12%', trend: 'up', icon: Clock, color: '#F59E0B' },
];

const InsightsScreen: React.FC = () => {
  return (
    <div style={{ maxWidth: 1000, margin: '0 auto' }}>
      <div style={{ marginBottom: 40 }}>
        <h2 style={{ fontSize: 32, fontWeight: 700, letterSpacing: '-0.02em', fontFamily: "'Plus Jakarta Sans', sans-serif" }}>Insights</h2>
        <p style={{ color: 'hsl(var(--muted-foreground))', fontSize: 16 }}>Detailed analytics of your agent performance.</p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 24, marginBottom: 32 }}>
        {METRICS.map((m, i) => {
           const Icon = m.icon;
           return (
            <motion.div 
              key={m.label} 
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.1 }}
              className="shadcn-card" 
              style={{ padding: 32 }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 24 }}>
                  <div style={{ 
                      width: 44, height: 44, borderRadius: 12, 
                      backgroundColor: 'rgba(255,255,255,0.03)', border: '1px solid var(--border)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center' 
                  }}>
                      <Icon size={20} color={m.color} />
                  </div>
                  <div style={{ 
                      display: 'flex', alignItems: 'center', gap: 4, 
                      fontSize: 13, fontWeight: 600, color: m.trend === 'up' ? '#10B981' : '#F43F5E',
                      background: m.trend === 'up' ? 'rgba(16,185,129,0.1)' : 'rgba(244,63,94,0.1)',
                      padding: '4px 8px', borderRadius: 99
                  }}>
                      <ArrowUp size={14} /> {m.change}
                  </div>
              </div>
              
              <div style={{ fontSize: 13, textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 600, color: 'hsl(var(--muted-foreground))', marginBottom: 8 }}>
                  {m.label}
              </div>
              <div style={{ fontSize: 42, fontWeight: 700, letterSpacing: '-0.02em', fontFamily: "'Plus Jakarta Sans', sans-serif", lineHeight: 1 }}>
                  {m.value}
              </div>
            </motion.div>
          );
        })}
      </div>
      
      {/* Chart Placeholder */}
      <motion.div 
        initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 }}
        className="shadcn-card" 
        style={{ 
            height: 400, display: 'flex', alignItems: 'center', justifyContent: 'center', 
            background: 'linear-gradient(180deg, rgba(20,20,22,0.4) 0%, rgba(9,9,11,0.4) 100%)',
            borderStyle: 'dashed'
        }}
      >
        <div style={{ textAlign: 'center' }}>
            <p style={{ color: 'hsl(var(--muted-foreground))', fontWeight: 500 }}>Performance Trends Chart</p>
            <p style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', opacity: 0.7 }}>Coming soon</p>
        </div>
      </motion.div>
    </div>
  );
};

export default InsightsScreen;
