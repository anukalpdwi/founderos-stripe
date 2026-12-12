import React, { useState } from 'react';
import { CheckCircle2, Loader2, ChevronDown, ChevronUp } from 'lucide-react';

interface AgentExecutionStepperProps {
  /** List of REAL status messages received from the backend so far. */
  completedSteps: string[];
  /** The current in-progress status message (null when done). */
  currentStep: string | null;
  /** Whether the agent has finished executing. */
  isDone: boolean;
}

export const AgentExecutionStepper: React.FC<AgentExecutionStepperProps> = ({ completedSteps, currentStep, isDone }) => {
  const [isExpanded, setIsExpanded] = useState(false);

  const totalVisible = completedSteps.length + (currentStep ? 1 : 0);

  return (
    <div style={{
      width: '100%', maxWidth: 640,
      background: 'rgba(24,24,28,0.7)', border: '1px solid rgba(255,255,255,0.06)',
      borderRadius: 16, overflow: 'hidden', marginTop: 16, backdropFilter: 'blur(16px)',
      boxShadow: '0 4px 24px rgba(0,0,0,0.3)'
    }}>
      {/* Header / Collapsed View */}
      <button 
        onClick={() => setIsExpanded(!isExpanded)}
        style={{
          width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '14px 20px', background: 'transparent', border: 'none', cursor: 'pointer',
          transition: 'background 0.2s'
        }}
        onMouseEnter={(e) => (e.currentTarget.style.background = 'rgba(255,255,255,0.03)')}
        onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          {isDone ? (
            <div style={{ width: 24, height: 24, borderRadius: '50%', background: 'rgba(16,185,129,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <CheckCircle2 size={15} color="#10B981" />
            </div>
          ) : (
            <div style={{ width: 24, height: 24, borderRadius: '50%', background: 'rgba(139,92,246,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <Loader2 size={15} color="#8B5CF6" style={{ animation: 'spin 1s linear infinite' }} />
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}>
            <span style={{ fontSize: 14, fontWeight: 600, color: isDone ? '#10B981' : 'white' }}>
              {isDone ? 'Execution Complete' : currentStep || 'Working...'}
            </span>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'rgba(255,255,255,0.35)', fontSize: 12 }}>
          {totalVisible > 0 && <span>{completedSteps.length} step{completedSteps.length !== 1 ? 's' : ''} done</span>}
          {isExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </div>
      </button>

      {/* Expanded Step List — only shows steps that actually happened */}
      {isExpanded && (completedSteps.length > 0 || currentStep) && (
        <div style={{ padding: '4px 20px 16px', borderTop: '1px solid rgba(255,255,255,0.04)' }}>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {completedSteps.map((step, idx) => (
              <li key={idx} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13, color: 'rgba(255,255,255,0.6)' }}>
                <CheckCircle2 size={14} color="#10B981" style={{ flexShrink: 0 }} />
                <span>{step}</span>
              </li>
            ))}
            {currentStep && !isDone && (
              <li style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13, color: '#A78BFA', fontWeight: 500 }}>
                <Loader2 size={14} color="#8B5CF6" style={{ flexShrink: 0, animation: 'spin 1s linear infinite' }} />
                <span>{currentStep}</span>
              </li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
};
