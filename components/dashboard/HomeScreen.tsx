import React, { useState, useRef, useEffect, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Sparkles, Bot, Trash2, Plus, Paperclip, ChevronDown, MessageSquare,
  LayoutDashboard, ArrowLeft, ArrowUp, Copy, Check, Target, Mail,
  Megaphone, Compass, Zap
} from 'lucide-react';

import MorningBrief from './MorningBrief';
import OutcomeStats from './OutcomeStats';
import AgentWorkforce from './AgentWorkforce';
import OpportunityDiscovery from './OpportunityDiscovery';
import { ArtifactCard } from './ArtifactCard';
import { AgentExecutionStepper } from './AgentExecutionStepper';
import { TaskDeliverableInspector } from './TaskDeliverableInspector';
import type { PersistentTask } from '../../types';

const parseMarkdown = (text: string) => {
  if (!text) return '';
  let html = text.replace(/</g, '&lt;').replace(/>/g, '&gt;');
  html = html.replace(/`([^`]+)`/g, '<code style="background: hsl(var(--secondary)); border: 1px solid hsl(var(--border)); padding: 2px 6px; border-radius: 6px; font-size: 0.86em; font-family: \'JetBrains Mono\', monospace; color: hsl(var(--foreground));">$1</code>');
  html = html.replace(/\*\*(.*?)\*\*/g, '<strong style="color: hsl(var(--foreground)); font-weight: 700;">$1</strong>');
  html = html.replace(/\*(.*?)\*/g, '<em style="color: hsl(var(--foreground)); opacity: 0.9;">$1</em>');
  html = html.replace(/^### (.*$)/gim, '<h3 style="color: hsl(var(--foreground)); font-weight: 700; font-size: 1.05em; margin-bottom: 6px; margin-top: 14px;">$1</h3>');
  html = html.replace(/^## (.*$)/gim, '<h2 style="color: hsl(var(--foreground)); font-weight: 700; font-size: 1.2em; margin-bottom: 8px; margin-top: 16px;">$1</h2>');
  html = html.replace(/^# (.*$)/gim, '<h1 style="color: hsl(var(--foreground)); font-weight: 800; font-size: 1.35em; margin-bottom: 8px; margin-top: 16px;">$1</h1>');
  html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer" style="color: hsl(var(--primary)); text-decoration: underline; font-weight: 600;">$1</a>');
  html = html.replace(/^---/gim, '<hr style="border: none; border-top: 1px solid hsl(var(--border)); margin: 20px 0;" />');
  return html;
};

const getGreeting = () => {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good Morning';
  if (hour < 17) return 'Good Afternoon';
  return 'Good Evening';
};

const FOCUS_MODES = [
  { id: 'all', label: 'All Agents', desc: 'Auto-route to best agent' },
  { id: 'lead_gen', label: 'Lead Gen', desc: 'Find & enrich ICP prospects' },
  { id: 'outreach', label: 'Outreach', desc: 'Draft & queue cold emails' },
  { id: 'marketing', label: 'Marketing', desc: 'LinkedIn & content engine' },
  { id: 'strategy', label: 'Strategy', desc: 'Research & founder advice' },
] as const;

const MISSION_STARTERS = [
  {
    icon: Target,
    accent: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
    title: 'Find ICP Leads',
    subtitle: '10 seed-stage AI startups with verified emails',
    prompt: 'Find 10 seed-stage AI startups in San Francisco with founder emails and key signals',
  },
  {
    icon: Mail,
    accent: 'text-violet-400 bg-violet-500/10 border-violet-500/20',
    title: 'Launch Outreach',
    subtitle: 'Personalized cold emails for top prospects',
    prompt: 'Draft personalized cold outreach emails for my top 5 prospects and queue them for approval',
  },
  {
    icon: Megaphone,
    accent: 'text-sky-400 bg-sky-500/10 border-sky-500/20',
    title: 'LinkedIn Authority Post',
    subtitle: 'High-signal founder story in your brand voice',
    prompt: 'Draft a high-engagement LinkedIn post about building an AI-native startup',
  },
  {
    icon: Compass,
    accent: 'text-amber-400 bg-amber-500/10 border-amber-500/20',
    title: 'Pipeline Audit',
    subtitle: 'Review stale deals & pending follow-ups',
    prompt: 'Audit my current pipeline, summarize stale deals, and draft follow-ups for the highest-priority ones',
  },
];

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  timestamp: Date;
  metadata?: any;
}

interface HomeScreenProps {
  userName: string;
  userId: string;
  onNavigate: (screen: string) => void;
}

const HomeScreen: React.FC<HomeScreenProps> = ({ userName, userId, onNavigate }) => {
  const [goalInput, setGoalInput] = useState('');
  const [focussed, setFocussed] = useState(false);
  const [isNewChatMode, setIsNewChatMode] = useState(false);
  const [selectedFocus, setSelectedFocus] = useState<string>('all');
  const [focusMenuOpen, setFocusMenuOpen] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<any[]>([]);
  const [isProcessing, setIsProcessing] = useState(false);
  const [streamingStatus, setStreamingStatus] = useState('');
  const [completedSteps, setCompletedSteps] = useState<string[]>([]);
  const [activeTask, setActiveTask] = useState<PersistentTask | null>(null);

  // Dashboard state
  const [stageStr, setStageStr] = useState<string>('Pre-revenue');
  const [prospectCount, setProspectCount] = useState<number | null>(null);
  const [showOnboarding, setShowOnboarding] = useState(false);

  const chatEndRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [attachedFileName, setAttachedFileName] = useState<string | null>(null);
  const [attachedFileText, setAttachedFileText] = useState<string>('');

  const isChatActive = messages.length > 0 || isProcessing || conversationId !== null || activeTask !== null;
  const activeFocusObj = FOCUS_MODES.find(m => m.id === selectedFocus) || FOCUS_MODES[0];

  const refreshActiveTask = async (taskId: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/v1/tasks/${taskId}`);
      if (res.ok) {
        const data = await res.json();
        setActiveTask(data);
      }
    } catch (e) {
      console.error('Failed to refresh task', e);
    }
  };

  const connectTaskSSE = (taskId: string) => {
    setIsProcessing(true);
    const eventSource = new EventSource(`http://localhost:8000/api/v1/tasks/${taskId}/events`);

    eventSource.addEventListener('step.started', (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data);
        setStreamingStatus(data.step_name || 'Working...');
      } catch (err) {}
    });

    eventSource.addEventListener('step.completed', (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data);
        setCompletedSteps(prev => {
          const item = data.output_summary || `Step ${data.step_number} completed`;
          return prev.includes(item) ? prev : [...prev, item];
        });
      } catch (err) {}
    });

    eventSource.addEventListener('approval.required', () => {
      refreshActiveTask(taskId).then(() => {
        setIsProcessing(false);
        setStreamingStatus('');
      });
      eventSource.close();
    });

    eventSource.addEventListener('task.completed', () => {
      refreshActiveTask(taskId).then(() => {
        setIsProcessing(false);
        setStreamingStatus('');
      });
      eventSource.close();
    });

    eventSource.addEventListener('task.failed', (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data);
        setMessages(prev => [...prev, {
          role: 'assistant',
          content: `❌ Mission failed: ${data.error_message || 'Unexpected failure'}`,
          timestamp: new Date(),
        }]);
      } catch (err) {}
      refreshActiveTask(taskId);
      setIsProcessing(false);
      setStreamingStatus('');
      eventSource.close();
    });

    eventSource.addEventListener('task.cancelled', () => {
      refreshActiveTask(taskId);
      setIsProcessing(false);
      setStreamingStatus('');
      eventSource.close();
    });

    eventSource.onerror = () => {
      refreshActiveTask(taskId).then(() => {
        fetch(`http://localhost:8000/api/v1/tasks/${taskId}`)
          .then(r => r.json())
          .then(t => {
            if (t.status === 'completed' || t.status === 'waiting_for_approval' || t.status === 'failed' || t.status === 'cancelled') {
              setIsProcessing(false);
              setStreamingStatus('');
              eventSource.close();
            }
          })
          .catch(() => {});
      });
    };
  };

  useEffect(() => {
    if (isChatActive) {
      chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, streamingStatus, isChatActive]);

  useEffect(() => {
    const handleReset = () => {
      setConversationId(null);
      setMessages([]);
      setActiveTask(null);
      setGoalInput('');
      setIsProcessing(false);
      setIsNewChatMode(false);
      localStorage.removeItem('founderos_active_task_id');
      localStorage.removeItem('founderos_active_conversation_id');
    };
    window.addEventListener('reset-home-dashboard', handleReset);
    return () => window.removeEventListener('reset-home-dashboard', handleReset);
  }, []);

  useEffect(() => {
    if (!userId) return;
    const loadData = async () => {
      try {
        const token = localStorage.getItem('auth_token');

        const res = await fetch(`http://localhost:8000/api/v1/jarvis/conversations/${userId}`);
        if (res.ok) {
          const data = await res.json();
          setConversations(data.conversations || []);
        }

        const stageRes = await fetch(`http://localhost:8000/api/v1/dashboard/stage`, {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (stageRes.ok) {
          const sData = await stageRes.json();
          setStageStr(sData.stage.replace('_', '-'));
        }

        const countRes = await fetch(`http://localhost:8000/api/v1/dashboard/prospect-count`, {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (countRes.ok) {
          const cData = await countRes.json();
          setProspectCount(cData.count || 0);
          if (cData.count === 0) setShowOnboarding(true);
        } else {
          setProspectCount(0);
          setShowOnboarding(true);
        }

        // Restore active conversation across page refresh
        const savedConvId = localStorage.getItem('founderos_active_conversation_id');
        if (savedConvId) {
          try {
            const msgRes = await fetch(`http://localhost:8000/api/v1/jarvis/conversations/${userId}/${savedConvId}`);
            if (msgRes.ok) {
              const msgData = await msgRes.json();
              const msgs = msgData.messages || [];
              if (msgs.length > 0) {
                setConversationId(savedConvId);
                setMessages(msgs.map((m: any) => ({
                  role: m.role,
                  content: m.content,
                  timestamp: new Date(m.created_at),
                  metadata: m.metadata ? JSON.parse(m.metadata) : {},
                })));
              }
            }
          } catch (e) {
            console.error('Failed to restore active conversation on load', e);
          }
        }

        const savedTaskId = localStorage.getItem('founderos_active_task_id');
        if (savedTaskId) {
          try {
            const taskRes = await fetch(`http://localhost:8000/api/v1/tasks/${savedTaskId}`);
            if (taskRes.ok) {
              const tData = await taskRes.json();
              if (tData.status === 'running' || tData.status === 'queued') {
                setActiveTask(tData);
                connectTaskSSE(tData.id);
              } else if (tData.status === 'waiting_for_approval' || tData.status === 'completed') {
                setActiveTask(tData);
                if (!savedConvId && tData.goal) {
                  setMessages([{ role: 'user', content: tData.goal, timestamp: new Date(tData.created_at || Date.now()) }]);
                }
              } else {
                localStorage.removeItem('founderos_active_task_id');
              }
            } else {
              localStorage.removeItem('founderos_active_task_id');
            }
          } catch (e) {
            console.error('Failed to restore active task on load', e);
          }
        }
      } catch (err) {
        console.error('Failed to load initial data:', err);
      }
    };
    loadData();
  }, [userId]);

  const loadSpecificConversation = async (id: string) => {
    if (isProcessing) return;
    setIsNewChatMode(false);
    setConversationId(id);
    localStorage.setItem('founderos_active_conversation_id', id);
    try {
      const msgRes = await fetch(`http://localhost:8000/api/v1/jarvis/conversations/${userId}/${id}`);
      if (!msgRes.ok) return;
      const msgData = await msgRes.json();
      const msgs = msgData.messages || [];

      setMessages(msgs.map((m: any) => ({
        role: m.role,
        content: m.content,
        timestamp: new Date(m.created_at),
        metadata: m.metadata ? JSON.parse(m.metadata) : {},
      })));
    } catch (err) {
      console.error('Failed to load specific conversation:', err);
    }
  };

  const handleDeleteConversation = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (isProcessing) return;
    if (!window.confirm('Are you sure you want to delete this past task?')) return;

    setConversations(prev => prev.filter(c => c.id !== id));
    if (conversationId === id) {
      setConversationId(null);
      setMessages([]);
      setGoalInput('');
    }
    try {
      await fetch(`http://localhost:8000/api/v1/jarvis/conversations/${userId}/${id}`, { method: 'DELETE' });
    } catch (err) {
      console.error('Failed to delete conversation:', err);
    }
  };

  const handleDashboardHome = () => {
    if (isProcessing) return;
    setIsNewChatMode(false);
    setConversationId(null);
    setMessages([]);
    setActiveTask(null);
    setGoalInput('');
    localStorage.removeItem('founderos_active_task_id');
    localStorage.removeItem('founderos_active_conversation_id');
  };

  const handleNewChat = () => {
    if (isProcessing) return;
    setIsNewChatMode(true);
    setConversationId(null);
    setMessages([]);
    setGoalInput('');
    setActiveTask(null);
    localStorage.removeItem('founderos_active_task_id');
    localStorage.removeItem('founderos_active_conversation_id');
  };

  const handleSend = async (inputOverride?: string) => {
    const rawText = (inputOverride || goalInput).trim();
    if (!rawText || isProcessing) return;
    const text = attachedFileText
      ? `${rawText}\n\n[Attached Context: ${attachedFileName}]\n${attachedFileText.slice(0, 3000)}`
      : rawText;
    if (attachedFileText) {
      setAttachedFileName(null);
      setAttachedFileText('');
    }

    setIsNewChatMode(false);
    setFocusMenuOpen(false);

    const userMsg: ChatMessage = { role: 'user', content: text, timestamp: new Date() };
    setMessages(prev => [...prev, userMsg]);
    setGoalInput('');
    setIsProcessing(true);
    setStreamingStatus('Analyzing...');
    setCompletedSteps([]);

    // Smart in-chat continuation when an active task is awaiting input or revision
    if (activeTask && activeTask.deliverable?.type === 'clarification') {
      try {
        const enrichedGoal = `${activeTask.goal} — ${text}`;
        const submitRes = await fetch('http://localhost:8000/api/v1/tasks/submit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: userId, goal: enrichedGoal, task_type: 'outreach' }),
        });
        if (submitRes.ok) {
          const createdTask: PersistentTask = await submitRes.json();
          localStorage.setItem('founderos_active_task_id', createdTask.id);
          setActiveTask(createdTask);
          connectTaskSSE(createdTask.id);
          return;
        }
      } catch (e) {
        console.warn('Clarification follow-up submit failed', e);
      }
    }

    if (activeTask && activeTask.status === 'waiting_for_approval') {
      const emailMatch = text.match(/\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b/);
      if (emailMatch) {
        try {
          const patchRes = await fetch(`http://localhost:8000/api/v1/tasks/${activeTask.id}/deliverable`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ recipient_email: emailMatch[0], channel: 'email' }),
          });
          if (patchRes.ok) {
            const updated = await patchRes.json();
            setActiveTask(updated);
            setMessages(prev => [...prev, {
              role: 'assistant',
              content: `Updated recipient email to **${emailMatch[0]}** and switched back to **Email**. Review and click **Approve & Send Email** above when ready.`,
              timestamp: new Date(),
            }]);
            setIsProcessing(false);
            return;
          }
        } catch (e) {
          console.warn('In-chat email update failed', e);
        }
      }

      const isRevisionOrChannelSwitch = /\b(shorter|longer|warmer|casual|formal|revise|rewrite|mention|change|switch\s+to|use\s+(?:linkedin|x|twitter|instagram|email))\b/i.test(text);
      if (isRevisionOrChannelSwitch) {
        const channelMatch = text.match(/\b(linkedin|twitter|x|instagram|email)\b/i);
        const targetChannel = channelMatch ? (channelMatch[1].toLowerCase() === 'twitter' ? 'x' : channelMatch[1].toLowerCase()) : undefined;
        try {
          const revRes = await fetch(`http://localhost:8000/api/v1/tasks/${activeTask.id}/revise`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ instruction: text, channel: targetChannel }),
          });
          if (revRes.ok) {
            const updated = await revRes.json();
            setActiveTask(updated);
            setMessages(prev => [...prev, {
              role: 'assistant',
              content: `Revised your ${targetChannel ? `**${targetChannel.toUpperCase()}** ` : ''}draft based on your instruction. You can inspect the diff above.`,
              timestamp: new Date(),
            }]);
            setIsProcessing(false);
            return;
          }
        } catch (e) {
          console.warn('In-chat revision failed', e);
        }
      }
    }

    // Route all conversational goals through Jarvis Orchestrator for multi-turn Instinct-level intelligence
    // (including knowledge checks, route discovery, pivots, content posting, Q&A, and ATXP send approvals).

    try {
      const res = await fetch('http://localhost:8000/api/v1/jarvis/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, message: text, conversation_id: conversationId }),
      });

      if (!res.ok) throw new Error('Jarvis error');

      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split('\n');
          buffer = parts.pop() || '';

          for (const part of parts) {
            if (!part.trim()) continue;
            try {
              const data = JSON.parse(part);
              if (data.type === 'status') {
                setStreamingStatus(prev => {
                  if (prev && prev !== 'Analyzing...' && prev !== data.message) {
                    setCompletedSteps(steps => (steps.includes(prev) ? steps : [...steps, prev]));
                  }
                  return data.message;
                });
              } else if (data.type === 'result') {
                setStreamingStatus(prev => {
                  if (prev && prev !== 'Analyzing...') {
                    setCompletedSteps(steps => (steps.includes(prev) ? steps : [...steps, prev]));
                  }
                  return '';
                });
                if (data.conversation_id && data.conversation_id !== conversationId) {
                  setConversationId(data.conversation_id);
                  localStorage.setItem('founderos_active_conversation_id', data.conversation_id);
                  fetch(`http://localhost:8000/api/v1/jarvis/conversations/${userId}`)
                    .then(r => r.json())
                    .then(d => setConversations(d.conversations || []))
                    .catch(() => {});
                }
                const assistantMsg: ChatMessage = {
                  role: 'assistant',
                  content: data.response,
                  timestamp: new Date(),
                  metadata: data.metadata,
                };
                setMessages(prev => [...prev, assistantMsg]);
              } else if (data.type === 'error') {
                throw new Error(data.message);
              }
            } catch (e) {
              console.error('Error parsing stream part', e);
            }
          }
        }
      }
    } catch (err: any) {
      setMessages(prev => [
        ...prev,
        {
          role: 'assistant',
          content: `❌ Error: ${err.message || 'Could not reach Jarvis'}`,
          timestamp: new Date(),
        },
      ]);
    } finally {
      setIsProcessing(false);
      setStreamingStatus('');
    }
  };

  const handleSuggestPrompt = (prompt: string) => {
    setGoalInput(prompt);
    setTimeout(() => {
      handleSend(prompt);
    }, 80);
  };

  const handleCopyMessage = (content: string, idx: number) => {
    navigator.clipboard?.writeText(content);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1800);
  };

  const groupedConversations = useMemo(() => {
    const today: any[] = [];
    const yesterday: any[] = [];
    const older: any[] = [];
    const todayDate = new Date();
    const yesterdayDate = new Date(todayDate);
    yesterdayDate.setDate(yesterdayDate.getDate() - 1);

    conversations.forEach(c => {
      const d = new Date(c.updated_at || c.created_at);
      if (d.toDateString() === todayDate.toDateString()) today.push(c);
      else if (d.toDateString() === yesterdayDate.toDateString()) yesterday.push(c);
      else older.push(c);
    });
    return { today, yesterday, older };
  }, [conversations]);

  const renderConvoItem = (c: any) => {
    const active = c.id === conversationId;
    return (
      <div
        key={c.id}
        onClick={() => loadSpecificConversation(c.id)}
        className={`group relative flex items-center gap-2.5 px-2.5 py-2 rounded-lg cursor-pointer transition-colors ${
          active
            ? 'bg-indigo-50 text-indigo-700 dark:bg-white/[0.08] dark:text-white'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-zinc-400 dark:hover:bg-white/[0.04] dark:hover:text-zinc-200'
        }`}
      >
        <MessageSquare
          size={13}
          className={`shrink-0 ${active ? 'text-indigo-600 dark:text-violet-400' : 'text-slate-400 group-hover:text-slate-600 dark:text-zinc-500 dark:group-hover:text-zinc-400'}`}
        />
        <span className={`flex-1 text-[12.5px] truncate ${active ? 'font-semibold' : 'font-medium'}`}>
          {c.title}
        </span>
        <button
          onClick={(e) => handleDeleteConversation(c.id, e)}
          aria-label="Delete conversation"
          className="opacity-0 group-hover:opacity-100 p-1 rounded text-zinc-500 hover:text-red-400 transition-all bg-transparent border-none cursor-pointer shrink-0"
        >
          <Trash2 size={12} />
        </button>
      </div>
    );
  };

  const renderComposer = (variant: 'hero' | 'compact' | 'floating') => {
    const isHero = variant === 'hero';
    const isCompact = variant === 'compact';

    return (
      <div className="relative w-full">
        <div
          className={`relative w-full rounded-2xl border transition-all duration-300 backdrop-blur-2xl ${
            focussed
              ? 'border-indigo-500/60 bg-white shadow-[0_12px_36px_-10px_rgba(79,70,229,0.22)] dark:border-violet-500/50 dark:bg-[#141419]/95 dark:shadow-[0_0_48px_-12px_rgba(139,92,246,0.3)]'
              : 'border-slate-200 bg-white hover:border-slate-300 shadow-[0_8px_28px_-10px_rgba(15,23,42,0.08)] dark:border-white/[0.1] dark:bg-[#111114]/90 dark:hover:border-white/[0.16] dark:shadow-[0_16px_40px_-14px_rgba(0,0,0,0.7)]'
          } ${isHero ? 'p-6 rounded-3xl' : isCompact ? 'p-4 px-5' : 'p-4 px-5'}`}
        >
          <textarea
            rows={isHero ? 3 : focussed || goalInput ? 2 : 1}
            placeholder={
              isHero
                ? 'Describe a goal, prospect criteria, or campaign...'
                : isCompact
                ? "What's your #1 goal this week? Ask Jarvis to find leads, draft outreach, or analyze..."
                : 'Reply to Jarvis...'
            }
            value={goalInput}
            onFocus={() => setFocussed(true)}
            onBlur={() => setFocussed(false)}
            onChange={(e) => setGoalInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            disabled={isProcessing}
            className={`w-full border-none bg-transparent text-slate-900 dark:text-white placeholder:text-slate-400 dark:placeholder:text-zinc-500 resize-none outline-none font-sans leading-relaxed ${
              isHero ? 'text-[16px]' : 'text-[14.5px]'
            } ${isProcessing ? 'opacity-50' : ''}`}
          />

          <div className={`flex items-center justify-between gap-3 ${isHero ? 'pt-3 mt-2 border-t border-slate-200/80 dark:border-white/[0.06]' : 'pt-2 mt-1 border-t border-slate-100 dark:border-white/[0.05]'}`}>
            <div className="relative flex items-center gap-2">
              <button
                type="button"
                onClick={() => setFocusMenuOpen(!focusMenuOpen)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200/70 border border-slate-200 text-xs font-medium text-slate-700 dark:bg-white/[0.05] dark:hover:bg-white/[0.09] dark:border-white/[0.07] dark:text-zinc-300 transition-colors cursor-pointer"
              >
                <Zap size={12} className="text-indigo-600 dark:text-violet-400" />
                <span>{activeFocusObj.label}</span>
                <ChevronDown size={12} className="text-slate-400 dark:text-zinc-500" />
              </button>

              {focusMenuOpen && (
                <div
                  className="absolute bottom-full left-0 mb-2 w-56 rounded-xl border border-slate-200 bg-white shadow-xl dark:border-white/[0.1] dark:bg-zinc-950/95 backdrop-blur-xl p-1.5 z-50"
                  onMouseLeave={() => setFocusMenuOpen(false)}
                >
                  {FOCUS_MODES.map(mode => (
                    <button
                      key={mode.id}
                      type="button"
                      onClick={() => {
                        setSelectedFocus(mode.id);
                        setFocusMenuOpen(false);
                      }}
                      className={`w-full text-left px-3 py-2 rounded-lg transition-colors cursor-pointer border-none flex flex-col ${
                        selectedFocus === mode.id
                          ? 'bg-indigo-50 text-indigo-700 dark:bg-violet-500/15 dark:text-white'
                          : 'bg-transparent text-slate-700 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-white/[0.06]'
                      }`}
                    >
                      <span className="text-xs font-semibold">{mode.label}</span>
                      <span className="text-[11px] text-zinc-500">{mode.desc}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".txt,.md,.csv,.json"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const reader = new FileReader();
                  reader.onload = () => {
                    setAttachedFileName(file.name);
                    setAttachedFileText(String(reader.result || ''));
                  };
                  reader.readAsText(file);
                  e.target.value = '';
                }}
              />
              {attachedFileName && (
                <span className="text-[11px] text-violet-300 bg-violet-500/15 border border-violet-500/25 px-2 py-0.5 rounded-md truncate max-w-[120px]">
                  {attachedFileName}
                </span>
              )}
              <button
                type="button"
                title="Attach context (.txt, .md, .csv, .json)"
                onClick={() => fileInputRef.current?.click()}
                className="p-2 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 dark:text-zinc-500 dark:hover:text-zinc-200 dark:hover:bg-white/[0.05] transition-colors bg-transparent border-none cursor-pointer"
              >
                <Paperclip size={15} />
              </button>

              <button
                type="button"
                onClick={() => handleSend()}
                disabled={isProcessing || !goalInput.trim()}
                className={`inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl text-xs font-semibold transition-all border-none ${
                  goalInput.trim() && !isProcessing
                    ? 'bg-indigo-600 text-white hover:bg-indigo-700 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 cursor-pointer shadow-sm'
                    : 'bg-slate-100 text-slate-400 dark:bg-white/[0.08] dark:text-zinc-500 cursor-not-allowed'
                }`}
              >
                <span>Execute</span>
                <ArrowUp size={13} strokeWidth={2.5} />
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="flex h-full w-full overflow-hidden relative">
      {/* ═══ Left History Sidebar (Refined & Compact) ═══ */}
      <aside className="w-[244px] shrink-0 flex flex-col px-3.5 py-5 border-r border-slate-200/80 bg-white/70 dark:border-white/[0.06] dark:bg-zinc-950/40 h-full">
        <div className="flex flex-col gap-2 mb-5">
          <button
            onClick={handleDashboardHome}
            className={`w-full px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center gap-2.5 transition-all cursor-pointer ${
              !isChatActive && !isNewChatMode
                ? 'bg-emerald-50 border border-emerald-200 text-emerald-700 dark:bg-emerald-500/[0.12] dark:border-emerald-500/30 dark:text-emerald-300'
                : 'bg-slate-50 border border-slate-200 text-slate-700 hover:bg-slate-100 dark:bg-white/[0.03] dark:border-white/[0.06] dark:text-zinc-300 dark:hover:bg-white/[0.07] dark:hover:text-white'
            }`}
          >
            <LayoutDashboard size={14} />
            <span>Dashboard Home</span>
          </button>

          <button
            onClick={handleNewChat}
            className={`w-full px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center justify-between transition-all cursor-pointer ${
              isNewChatMode && !isChatActive
                ? 'bg-indigo-600 border border-indigo-600 text-white shadow-sm dark:bg-violet-500/20 dark:border-violet-500/40 dark:text-violet-200'
                : 'bg-indigo-50 border border-indigo-200 text-indigo-700 hover:bg-indigo-100 dark:bg-violet-500/10 dark:border-violet-500/20 dark:text-violet-300 dark:hover:bg-violet-500/[0.18]'
            }`}
          >
            <span className="flex items-center gap-2.5">
              <Plus size={14} />
              <span>New Chat</span>
            </span>
            <Sparkles size={12} className="opacity-80" />
          </button>
        </div>

        <div className="overflow-y-auto flex-1 pr-1 space-y-5 custom-scrollbar">
          {groupedConversations.today.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-[0.12em] mb-1.5 px-2.5">
                Today
              </div>
              <div className="space-y-0.5">{groupedConversations.today.map(renderConvoItem)}</div>
            </div>
          )}

          {groupedConversations.yesterday.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-[0.12em] mb-1.5 px-2.5">
                Yesterday
              </div>
              <div className="space-y-0.5">{groupedConversations.yesterday.map(renderConvoItem)}</div>
            </div>
          )}

          {groupedConversations.older.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-[0.12em] mb-1.5 px-2.5">
                Previous 7 Days
              </div>
              <div className="space-y-0.5">{groupedConversations.older.slice(0, 15).map(renderConvoItem)}</div>
            </div>
          )}

          {conversations.length === 0 && (
            <div className="text-xs text-zinc-600 px-2.5 py-3 italic">
              No past missions yet.
            </div>
          )}
        </div>
      </aside>

      {/* ═══ Main Canvas: Dashboard Home / New Chat / Active Chat ═══ */}
      <div className="flex-1 flex flex-col h-full overflow-hidden relative">
        <div ref={scrollContainerRef} className="flex-1 overflow-y-auto flex flex-col custom-scrollbar">

          {/* ─── VIEW 1: DASHBOARD HOME ─── */}
          {!isChatActive && !isNewChatMode && (
            <div className="relative w-full">
              {/* Subtle Atmospheric Top Aura */}
              <div
                className="pointer-events-none absolute top-0 left-1/2 -translate-x-1/2 w-[780px] h-[260px] opacity-30 blur-[110px]"
                style={{
                  background: 'radial-gradient(ellipse at top, rgba(139,92,246,0.28), rgba(16,185,129,0.14) 55%, transparent 80%)',
                }}
              />

              <div className="relative z-10 w-full max-w-[1160px] mx-auto px-8 lg:px-10 py-9 pb-20 flex flex-col gap-8">

                {/* Executive Header */}
                <header className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2.5 mb-2.5">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white border border-slate-200 text-[10px] font-semibold text-slate-700 dark:bg-white/[0.04] dark:border-white/[0.08] dark:text-zinc-300 uppercase tracking-[0.12em] shadow-xs">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                        {stageStr} Stage
                      </span>
                      <button
                        onClick={() => onNavigate('settings')}
                        className="text-xs text-slate-500 hover:text-slate-900 dark:text-zinc-500 dark:hover:text-zinc-200 transition-colors bg-transparent border-none cursor-pointer underline decoration-slate-300 dark:decoration-white/15 underline-offset-4"
                      >
                        Change stage
                      </button>
                    </div>
                    <h1 className="text-3xl sm:text-[38px] font-extrabold tracking-[-0.035em] text-slate-900 dark:text-white leading-tight">
                      {getGreeting()},{' '}
                      <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-emerald-600 dark:from-violet-400 dark:via-fuchsia-300 dark:to-emerald-400 bg-clip-text text-transparent">
                        {userName}.
                      </span>
                    </h1>
                  </div>

                  <button
                    onClick={handleNewChat}
                    className="self-start sm:self-auto inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-xs font-semibold text-slate-800 dark:bg-white/[0.06] dark:hover:bg-white/[0.1] dark:border-white/[0.1] dark:text-white transition-all cursor-pointer shrink-0 shadow-sm"
                  >
                    <Sparkles size={14} className="text-indigo-600 dark:text-violet-400" />
                    <span>New Jarvis Mission</span>
                  </button>
                </header>

                {/* Hero Command Bar + 1-Tap Quick Missions */}
                <div className="space-y-3">
                  {renderComposer('compact')}
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] font-medium text-slate-500 dark:text-zinc-500 mr-1">Quick launch:</span>
                    {MISSION_STARTERS.map((starter) => {
                      const Icon = starter.icon;
                      return (
                        <button
                          key={starter.title}
                          type="button"
                          onClick={() => handleSend(starter.prompt)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white hover:bg-indigo-50/60 border border-slate-200 hover:border-indigo-200 text-xs font-medium text-slate-700 hover:text-indigo-700 dark:bg-white/[0.03] dark:hover:bg-white/[0.08] dark:border-white/[0.07] dark:hover:border-white/[0.15] dark:text-zinc-300 dark:hover:text-white transition-all cursor-pointer shadow-2xs"
                        >
                          <Icon size={12} className="text-indigo-600 dark:text-violet-400" />
                          <span>{starter.title}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Section 1: Outcome Metrics (KPI Strip) */}
                {!showOnboarding && <OutcomeStats />}

                {/* Section 2: Jarvis Priorities (Deduplicated & Calm) */}
                <MorningBrief onSuggestPrompt={handleSuggestPrompt} />

                {/* Onboarding OR Active AI Workforce */}
                {showOnboarding ? (
                  <OpportunityDiscovery
                    onComplete={() => {
                      setShowOnboarding(false);
                      setProspectCount(prev => (prev || 0) + 1);
                    }}
                    onNavigate={onNavigate}
                  />
                ) : (
                  <AgentWorkforce onNavigate={onNavigate} />
                )}
              </div>
            </div>
          )}

          {/* ─── VIEW 2: NEW CHAT (ZERO-NOISE AI STUDIO) ─── */}
          {!isChatActive && isNewChatMode && (
            <div className="flex-1 flex flex-col items-center justify-center px-8 py-12 relative">
              {/* Subtle Ambient Aura */}
              <div
                className="pointer-events-none absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[560px] h-[360px] rounded-full opacity-35 blur-[120px]"
                style={{
                  background: 'radial-gradient(circle, rgba(139,92,246,0.28) 0%, rgba(16,185,129,0.14) 55%, transparent 75%)',
                }}
              />

              <motion.div
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
                className="w-full max-w-[740px] relative z-10 flex flex-col items-center gap-7"
              >
                {/* Jarvis Emblem + Heading */}
                <div className="text-center space-y-3">
                  <div className="mx-auto w-12 h-12 rounded-2xl bg-gradient-to-br from-violet-500/20 to-emerald-500/15 border border-white/[0.12] flex items-center justify-center shadow-[0_0_30px_-5px_rgba(139,92,246,0.35)]">
                    <Sparkles size={22} className="text-violet-300" />
                  </div>
                  <h1 className="text-3xl sm:text-[34px] font-extrabold tracking-[-0.03em] text-slate-900 dark:text-white">
                    What are we building, <span className="text-indigo-600 dark:text-violet-300">{userName}</span>?
                  </h1>
                  <p className="text-sm text-slate-500 dark:text-zinc-400 max-w-md mx-auto leading-relaxed">
                    Delegate lead discovery, personalized outreach, content, or strategic research to Jarvis.
                  </p>
                </div>

                {/* Flagship Composer */}
                {renderComposer('hero')}

                {/* Curated Mission Starters (2x2 Grid) */}
                <div className="w-full grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  {MISSION_STARTERS.map((starter, idx) => {
                    const Icon = starter.icon;
                    return (
                      <motion.button
                        key={starter.title}
                        initial={{ opacity: 0, y: 8 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ delay: 0.08 + idx * 0.04 }}
                        onClick={() => handleSend(starter.prompt)}
                        className="group text-left p-5 rounded-2xl border border-slate-200 bg-white hover:bg-slate-50/80 hover:border-indigo-200 dark:border-white/[0.08] dark:bg-[#111114]/90 dark:hover:bg-[#16161b] dark:hover:border-white/[0.16] transition-all cursor-pointer flex items-start gap-3.5 shadow-[0_6px_20px_-10px_rgba(15,23,42,0.08)]"
                      >
                        <div className={`w-8 h-8 rounded-lg border flex items-center justify-center shrink-0 mt-0.5 ${starter.accent}`}>
                          <Icon size={15} />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="text-[13px] font-semibold text-slate-900 group-hover:text-indigo-700 dark:text-zinc-100 dark:group-hover:text-white transition-colors">
                            {starter.title}
                          </div>
                          <div className="text-xs text-slate-500 group-hover:text-slate-600 dark:text-zinc-500 dark:group-hover:text-zinc-400 mt-0.5 line-clamp-1">
                            {starter.subtitle}
                          </div>
                        </div>
                      </motion.button>
                    );
                  })}
                </div>
              </motion.div>
            </div>
          )}

          {/* ─── VIEW 3: ACTIVE CHAT ─── */}
          {isChatActive && (
            <div className="flex-1 w-full max-w-[820px] mx-auto px-6 py-7 pb-48">
              {/* Chat Top Bar */}
              <div className="flex items-center justify-between mb-7 pb-3.5 border-b border-slate-200 dark:border-white/[0.07]">
                <button
                  onClick={handleDashboardHome}
                  className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white hover:bg-slate-50 border border-slate-200 text-xs font-semibold text-slate-700 dark:bg-white/[0.05] dark:hover:bg-white/[0.1] dark:border-white/[0.08] dark:text-zinc-200 transition-colors cursor-pointer"
                >
                  <ArrowLeft size={13} />
                  <span>Dashboard</span>
                </button>

                <div className="flex items-center gap-3">
                  <span className="text-xs font-medium text-slate-500 dark:text-zinc-400">
                    {activeTask ? 'Mission Deliverable' : conversationId ? 'Session History' : 'Jarvis Co-Founder'}
                  </span>
                  <button
                    onClick={handleNewChat}
                    disabled={isProcessing}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 text-xs font-semibold text-indigo-700 dark:bg-violet-500/[0.12] dark:hover:bg-violet-500/20 dark:border-violet-500/25 dark:text-violet-300 transition-colors cursor-pointer disabled:opacity-40"
                  >
                    <Plus size={12} />
                    <span>New Chat</span>
                  </button>
                </div>
              </div>

              {/* Message Thread */}
              <div className="space-y-8">
                {messages.map((msg, i) => (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    className={`flex gap-4 items-start ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                  >
                    {msg.role === 'assistant' && (
                      <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-emerald-50 to-indigo-50 border border-slate-200 dark:from-emerald-500/25 dark:to-violet-500/25 dark:border-white/[0.12] flex items-center justify-center shrink-0 mt-0.5">
                        <Bot size={16} className="text-emerald-600 dark:text-emerald-300" />
                      </div>
                    )}

                    <div
                      className={`group relative flex flex-col ${
                        msg.role === 'user'
                          ? 'max-w-[78%] rounded-2xl px-4 py-3 bg-indigo-50 border border-indigo-200/80 dark:bg-violet-500/[0.12] dark:border-violet-500/20'
                          : 'flex-1 min-w-0 rounded-2xl px-5 py-4 bg-white border border-slate-200/80 shadow-xs dark:bg-transparent dark:border-transparent dark:px-0 dark:py-0 dark:shadow-none'
                      }`}
                    >
                      <div
                        className="text-[15px] leading-[1.7] text-slate-800 dark:text-zinc-100 whitespace-pre-wrap break-words"
                        dangerouslySetInnerHTML={{
                          __html:
                            msg.role === 'assistant'
                              ? parseMarkdown(msg.content)
                              : msg.content.replace(/</g, '&lt;').replace(/>/g, '&gt;'),
                        }}
                      />

                      {msg.role === 'assistant' && (
                        <div className="mt-2 flex items-center gap-2 opacity-0 group-hover:opacity-100 transition-opacity">
                          <button
                            onClick={() => handleCopyMessage(msg.content, i)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] text-zinc-500 hover:text-zinc-200 hover:bg-white/[0.05] transition-colors bg-transparent border-none cursor-pointer"
                          >
                            {copiedIdx === i ? (
                              <>
                                <Check size={11} className="text-emerald-400" />
                                <span className="text-emerald-400">Copied</span>
                              </>
                            ) : (
                              <>
                                <Copy size={11} />
                                <span>Copy</span>
                              </>
                            )}
                          </button>
                        </div>
                      )}

                      {msg.role === 'assistant' && msg.metadata?.suggested_actions && Array.isArray(msg.metadata.suggested_actions) && !msg.metadata.artifact_type && (
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          {msg.metadata.suggested_actions.map((act: { label: string; action: string }, aIdx: number) => (
                            <button
                              key={`${act.action}-${aIdx}`}
                              type="button"
                              onClick={() => {
                                if (act.action === 'copy_message') {
                                  handleCopyMessage(msg.metadata?.copy_text || msg.content, i);
                                } else if (act.action.startsWith('open_url:')) {
                                  window.open(act.action.slice('open_url:'.length), '_blank', 'noopener,noreferrer');
                                } else if (act.action === 'send_emails') {
                                  handleSend('Send it');
                                } else if (act.action === 'post_it') {
                                  handleSend('Post it');
                                } else if (act.action === 'reconnect_linkedin') {
                                  fetch(`http://localhost:8000/api/v1/accounts/linkedin/auth?user_id=${userId}`)
                                    .then(r => r.json())
                                    .then(d => {
                                      if (d.auth_url) {
                                        const onOAuthMsg = (ev: MessageEvent) => {
                                          if (ev.data?.type === 'linkedin_oauth_success') {
                                            window.removeEventListener('message', onOAuthMsg);
                                            setMessages(prev => [...prev, {
                                              role: 'assistant',
                                              content: `LinkedIn reconnected as **${ev.data.profile?.name || 'your account'}**! Publishing your saved post now...`,
                                              timestamp: new Date(),
                                            }]);
                                            setTimeout(() => handleSend('Post it'), 400);
                                          }
                                        };
                                        window.addEventListener('message', onOAuthMsg);
                                        window.open(d.auth_url, 'linkedin-oauth', 'width=600,height=700,popup=yes');
                                      } else {
                                        onNavigate('settings');
                                      }
                                    })
                                    .catch(() => onNavigate('settings'));
                                } else if (act.action === 'check_email_routes') {
                                  handleSend('mail him');
                                } else if (act.action === 'use_x') {
                                  handleSend('use X');
                                } else if (act.action === 'navigate_outreach') {
                                  onNavigate('outreach');
                                } else if (act.action === 'navigate_crm') {
                                  onNavigate('crm');
                                }
                              }}
                              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer border ${
                                aIdx === 0
                                  ? 'bg-indigo-600 hover:bg-indigo-700 border-indigo-600 text-white dark:bg-violet-500/20 dark:hover:bg-violet-500/30 dark:border-violet-500/40 dark:text-violet-200'
                                  : 'bg-slate-50 hover:bg-slate-100 border-slate-200 text-slate-700 dark:bg-white/[0.05] dark:hover:bg-white/[0.1] dark:border-white/[0.1] dark:text-zinc-200'
                              }`}
                            >
                              {act.action === 'copy_message' && copiedIdx === i ? 'Copied!' : act.label}
                            </button>
                          ))}
                        </div>
                      )}

                      {msg.metadata && msg.metadata.artifact_type && (
                        <ArtifactCard
                          metadata={msg.metadata}
                          onActionClick={(action) => {
                            if (action === 'navigate_crm') onNavigate('crm');
                            if (action === 'navigate_outreach') onNavigate('outreach');
                            if (action === 'send_all') handleSend('Send it');
                          }}
                        />
                      )}
                    </div>

                    {msg.role === 'user' && (
                      <div className="w-8 h-8 rounded-full bg-indigo-100 border border-indigo-200 dark:bg-white/[0.08] dark:border-white/[0.1] flex items-center justify-center shrink-0 mt-0.5 text-xs font-bold text-indigo-700 dark:text-zinc-200">
                        {userName.charAt(0).toUpperCase()}
                      </div>
                    )}
                  </motion.div>
                ))}
              </div>

              <AnimatePresence>
                {isProcessing && (
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    className="mt-6 mb-6"
                  >
                    <AgentExecutionStepper
                      completedSteps={completedSteps}
                      currentStep={streamingStatus || null}
                      isDone={false}
                    />
                  </motion.div>
                )}
              </AnimatePresence>

              {activeTask && (
                <div className="mt-6 mb-8">
                  <TaskDeliverableInspector
                    task={activeTask}
                    onRefresh={() => refreshActiveTask(activeTask.id)}
                    onClose={() => {
                      setActiveTask(null);
                      localStorage.removeItem('founderos_active_task_id');
                    }}
                  />
                </div>
              )}

              <div ref={chatEndRef} className="h-1" />
            </div>
          )}
        </div>

        {/* Floating Bottom Composer in Active Chat */}
        {isChatActive && (
          <div
            className="absolute bottom-0 inset-x-0 px-6 pb-6 pt-8 flex justify-center z-10 pointer-events-none"
            style={{ background: 'linear-gradient(to top, hsl(var(--background)) 55%, transparent)' }}
          >
            <div className="w-full max-w-[820px] pointer-events-auto">
              {renderComposer('floating')}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default HomeScreen;
