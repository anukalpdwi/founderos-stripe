import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  ArrowLeft, Clock, CheckCircle2, Loader2, Circle, Eye, Filter, ArrowUpRight,
  Plus, RefreshCw, Send, AlertTriangle
} from 'lucide-react';
import type { PersistentTask } from '../../types';
import { TaskDeliverableInspector } from './TaskDeliverableInspector';
import { useAuth } from '../AuthContext';

export const WorkScreen: React.FC = () => {
  const { user } = useAuth();
  const userId = user?.id || 'default_founder';

  const [tasks, setTasks] = useState<PersistentTask[]>([]);
  const [selectedTask, setSelectedTask] = useState<PersistentTask | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [newGoalInput, setNewGoalInput] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadTasks = async () => {
    setIsLoading(true);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/user/${userId}`);
      if (res.ok) {
        const data = await res.json();
        setTasks(data);
        // If a task is currently selected, update its reference
        if (selectedTask) {
          const updated = data.find((t: PersistentTask) => t.id === selectedTask.id);
          if (updated) setSelectedTask(updated);
        }
      }
    } catch (e) {
      console.error('Failed to load persistent tasks', e);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadTasks();
    // Auto-refresh active running tasks every 5 seconds
    const interval = setInterval(() => {
      loadTasks();
    }, 5000);
    return () => clearInterval(interval);
  }, [userId]);

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newGoalInput.trim() || isSubmitting) return;

    setIsSubmitting(true);
    try {
      const res = await fetch('http://localhost:8000/api/v1/tasks/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: userId,
          goal: newGoalInput.trim(),
          task_type: 'outreach',
        }),
      });
      if (res.ok) {
        const createdTask = await res.json();
        setNewGoalInput('');
        await loadTasks();
        setSelectedTask(createdTask);
      }
    } catch (e) {
      console.error('Failed to submit new task', e);
    } finally {
      setIsSubmitting(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'completed':
        return { text: 'Completed', bg: 'rgba(16,185,129,0.1)', color: '#10B981', border: 'rgba(16,185,129,0.3)' };
      case 'waiting_for_approval':
        return { text: 'Awaiting Approval', bg: 'rgba(139,92,246,0.15)', color: '#A78BFA', border: 'rgba(139,92,246,0.3)' };
      case 'running':
        return { text: 'Running', bg: 'rgba(59,130,246,0.15)', color: '#60A5FA', border: 'rgba(59,130,246,0.3)' };
      case 'failed':
        return { text: 'Failed', bg: 'rgba(239,68,68,0.15)', color: '#F87171', border: 'rgba(239,68,68,0.3)' };
      case 'cancelled':
        return { text: 'Cancelled', bg: 'rgba(107,114,128,0.15)', color: '#9CA3AF', border: 'rgba(107,114,128,0.3)' };
      default:
        return { text: 'Queued', bg: 'rgba(255,255,255,0.05)', color: '#D1D5DB', border: 'rgba(255,255,255,0.1)' };
    }
  };

  return (
    <div style={{ maxWidth: 1000, margin: '0 auto', paddingBottom: 60 }}>
      <AnimatePresence mode="wait">
        {!selectedTask ? (
          <motion.div key="list" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }}>
            {/* Header */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 28 }}>
              <div>
                <h2 style={{ fontSize: 28, fontWeight: 700, letterSpacing: '-0.02em', marginBottom: 6 }}>
                  Execution Engine & Workspaces
                </h2>
                <p style={{ color: 'hsl(var(--muted-foreground))', fontSize: 15 }}>
                  Durable task lifecycle tracking, live step streams, and inspectable deliverables.
                </p>
              </div>
              <button
                onClick={loadTasks}
                disabled={isLoading}
                className="shadcn-btn-secondary"
                style={{ gap: 8, height: 38, padding: '0 14px', fontSize: 13, cursor: 'pointer' }}
              >
                <RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} /> Refresh
              </button>
            </div>

            {/* Quick Task Dispatch Form */}
            <form onSubmit={handleCreateTask} style={{ marginBottom: 28 }}>
              <div style={{
                display: 'flex', gap: 10, padding: 8, borderRadius: 14,
                background: 'rgba(24,24,28,0.7)', border: '1px solid rgba(255,255,255,0.08)',
                backdropFilter: 'blur(16px)'
              }}>
                <input
                  type="text"
                  placeholder="Dispatch new mission (e.g. 'Write outreach to Vivek Raghavan at Sarvam AI regarding sovereign models')..."
                  value={newGoalInput}
                  onChange={(e) => setNewGoalInput(e.target.value)}
                  style={{
                    flex: 1, background: 'transparent', border: 'none', outline: 'none',
                    color: '#FFFFFF', fontSize: 14, padding: '8px 14px'
                  }}
                />
                <button
                  type="submit"
                  disabled={!newGoalInput.trim() || isSubmitting}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 6,
                    padding: '8px 18px', borderRadius: 10, background: '#8B5CF6',
                    border: 'none', color: '#FFFFFF', fontSize: 13, fontWeight: 600,
                    cursor: newGoalInput.trim() ? 'pointer' : 'default', opacity: newGoalInput.trim() ? 1 : 0.5
                  }}
                >
                  <Send size={14} /> {isSubmitting ? 'Dispatching...' : 'Dispatch'}
                </button>
              </div>
            </form>

            {/* Tasks Table */}
            <div className="shadcn-card" style={{ overflow: 'hidden', padding: 0 }}>
              {tasks.length === 0 ? (
                <div style={{ padding: 48, textAlign: 'center', color: 'hsl(var(--muted-foreground))' }}>
                  {isLoading ? 'Loading active missions...' : 'No missions dispatched yet. Enter a goal above to start!'}
                </div>
              ) : (
                <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                  <thead style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--border)' }}>
                    <tr>
                      <th style={{ textAlign: 'left', padding: '16px 24px', fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Mission</th>
                      <th style={{ textAlign: 'left', padding: '16px 20px', fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Status</th>
                      <th style={{ textAlign: 'left', padding: '16px 20px', fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Current Step</th>
                      <th style={{ textAlign: 'right', padding: '16px 24px', fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tasks.map((task, i) => {
                      const badge = getStatusBadge(task.status);
                      return (
                        <tr
                          key={task.id}
                          onClick={() => setSelectedTask(task)}
                          style={{
                            borderBottom: i < tasks.length - 1 ? '1px solid var(--border)' : 'none',
                            cursor: 'pointer', transition: 'background 150ms'
                          }}
                          onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(255,255,255,0.03)'}
                          onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '18px 24px' }}>
                            <div style={{ fontWeight: 600, fontSize: 14, color: '#FFFFFF' }}>{task.goal}</div>
                            <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.4)', marginTop: 4, fontFamily: 'monospace' }}>
                              {task.id} • {task.task_type}
                            </div>
                          </td>
                          <td style={{ padding: '18px 20px' }}>
                            <div style={{
                              display: 'inline-flex', alignItems: 'center', gap: 6,
                              padding: '3px 10px', borderRadius: 99, fontSize: 12, fontWeight: 600,
                              background: badge.bg, color: badge.color, border: `1px solid ${badge.border}`
                            }}>
                              {task.status === 'running' && <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'currentColor', animation: 'pulse 1.5s infinite' }} />}
                              {badge.text}
                            </div>
                          </td>
                          <td style={{ padding: '18px 20px', fontSize: 13, color: 'rgba(255,255,255,0.7)' }}>
                            {task.current_step || (task.status === 'completed' ? 'All steps verified' : 'Queued')}
                          </td>
                          <td style={{ padding: '18px 24px', textAlign: 'right' }}>
                            <div style={{
                              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                              width: 30, height: 30, borderRadius: 8, background: 'rgba(255,255,255,0.04)',
                              color: 'rgba(255,255,255,0.7)'
                            }}>
                              <ArrowUpRight size={15} />
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </motion.div>
        ) : (
          <motion.div key="details" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }}>
            <button
              onClick={() => setSelectedTask(null)}
              style={{
                display: 'inline-flex', alignItems: 'center', gap: 6, background: 'transparent',
                border: 'none', color: 'rgba(255,255,255,0.6)', cursor: 'pointer', marginBottom: 20,
                fontSize: 14, fontWeight: 500
              }}
            >
              <ArrowLeft size={16} /> Back to all missions
            </button>

            <TaskDeliverableInspector
              task={selectedTask}
              onRefresh={loadTasks}
              onClose={() => setSelectedTask(null)}
            />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export default WorkScreen;
