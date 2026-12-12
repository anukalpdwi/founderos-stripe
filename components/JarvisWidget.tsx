import React, { useState, useEffect, useRef, useCallback } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  MessageSquare, X, Send, Bot, User, Sparkles,
  ChevronDown, Loader2, Zap, Maximize2, Minimize2,
  RotateCcw, Trash2
} from 'lucide-react';
import PremiumLoader from './PremiumLoader';

// =============================================================================
// TYPES
// =============================================================================

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  agent_used?: string;
  intent?: string;
  timestamp: Date;
  metadata?: Record<string, any>;
}

interface Conversation {
  id: string;
  title: string;
  message_count: number;
  updated_at: string;
}

interface JarvisWidgetProps {
  userId: string;
  theme: 'dark' | 'light';
}

// =============================================================================
// API HELPER
// =============================================================================

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function sendToJarvis(userId: string, message: string, conversationId?: string | null) {
  const res = await fetch(`${API_BASE}/api/v1/jarvis/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      user_id: userId,
      message,
      conversation_id: conversationId || null,
    }),
  });
  if (!res.ok) throw new Error(`Jarvis API error: ${res.status}`);
  return res.json();
}

async function fetchConversations(userId: string) {
  const res = await fetch(`${API_BASE}/api/v1/jarvis/conversations/${userId}`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.conversations || [];
}

async function fetchMessages(userId: string, conversationId: string) {
  const res = await fetch(`${API_BASE}/api/v1/jarvis/conversations/${userId}/${conversationId}`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.messages || [];
}


// =============================================================================
// MARKDOWN-ISH RENDERER (lightweight)
// =============================================================================

function renderMarkdown(text: string): string {
  let html = text
    // Headers
    .replace(/^### (.+)$/gm, '<h4 class="font-bold text-sm mt-3 mb-1">$1</h4>')
    .replace(/^## (.+)$/gm, '<h3 class="font-bold text-base mt-3 mb-1">$1</h3>')
    .replace(/^# (.+)$/gm, '<h2 class="font-bold text-lg mt-3 mb-1">$1</h2>')
    // Bold
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    // Italic
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    // Code inline
    .replace(/`([^`]+)`/g, '<code class="bg-black/10 dark:bg-white/10 px-1 py-0.5 rounded text-xs font-mono">$1</code>')
    // Bullet lists
    .replace(/^- (.+)$/gm, '<li class="ml-4 list-disc text-sm">$1</li>')
    .replace(/^• (.+)$/gm, '<li class="ml-4 list-disc text-sm">$1</li>')
    // Numbered lists
    .replace(/^\d+\. (.+)$/gm, '<li class="ml-4 list-decimal text-sm">$1</li>')
    // Blockquotes
    .replace(/^> (.+)$/gm, '<blockquote class="border-l-2 border-emerald-500/50 pl-3 my-2 text-sm italic opacity-80">$1</blockquote>')
    // Horizontal rules
    .replace(/^---$/gm, '<hr class="border-white/10 my-3" />')
    // Line breaks
    .replace(/\n/g, '<br/>');
  
  return html;
}


// =============================================================================
// QUICK ACTION CHIPS
// =============================================================================

const QUICK_ACTIONS = [
  { label: '✍️ Write a post', prompt: 'Write a LinkedIn post about ' },
  { label: '💡 Business idea', prompt: 'Give me advice on ' },
  { label: '📊 Show my posts', prompt: 'Show me my recent posts' },
  { label: '🔬 Market research', prompt: 'Research the market for ' },
];


// =============================================================================
// ANIMATED MARKDOWN RENDERER
// =============================================================================

const AnimatedMarkdown: React.FC<{ content: string; isAnimated: boolean }> = ({ content, isAnimated }) => {
  const lines = content.split('\n');
  
  if (!isAnimated) {
    return <div className="text-sm leading-relaxed prose-sm" dangerouslySetInnerHTML={{ __html: renderMarkdown(content) }} />;
  }

  return (
    <div className="text-sm leading-relaxed prose-sm flex flex-col gap-[2px]">
      {lines.map((line, i) => (
        <motion.div
          key={i}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: i * 0.08, ease: "easeOut" }}
          dangerouslySetInnerHTML={{ __html: line.trim() ? renderMarkdown(line) : '<div class="h-2"></div>' }}
        />
      ))}
    </div>
  );
};


// =============================================================================
// MESSAGE BUBBLE COMPONENT
// =============================================================================

const MessageBubble: React.FC<{ msg: Message; theme: string }> = ({ msg, theme }) => {
  const isUser = msg.role === 'user';
  const isDark = theme === 'dark';
  
  return (
    <motion.div
      initial={{ opacity: 0, y: 10, scale: 0.95 }}
      animate={{ opacity: 1, y: 0, scale: 1.0 }}
      transition={{ duration: 0.2 }}
      className={`flex gap-2.5 ${isUser ? 'flex-row-reverse' : 'flex-row'} mb-4`}
    >
      {/* Avatar */}
      <div className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
        isUser
          ? 'bg-gradient-to-br from-blue-500 to-indigo-500'
          : 'bg-gradient-to-br from-emerald-400 to-cyan-500 shadow-[0_0_12px_rgba(0,220,130,0.3)]'
      }`}>
        {isUser 
          ? <User className="w-3.5 h-3.5 text-white" />
          : <Bot className="w-3.5 h-3.5 text-white" />
        }
      </div>
      
      {/* Content */}
      <div className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 ${
        isUser
          ? isDark
            ? 'bg-blue-600/90 text-white rounded-br-md'
            : 'bg-blue-500 text-white rounded-br-md'
          : isDark
            ? 'bg-white/[0.07] text-gray-100 border border-white/[0.08] rounded-bl-md'
            : 'bg-gray-100 text-gray-800 border border-gray-200 rounded-bl-md'
      }`}>
        {isUser ? (
          <p className="text-sm leading-relaxed">{msg.content}</p>
        ) : (
          <AnimatedMarkdown content={msg.content} isAnimated={true} />
        )}
        
        {/* Render Action Buttons if available */}
        {!isUser && msg.metadata?.suggested_actions && (
          <motion.div 
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.8 }}
            className="mt-4 flex flex-col sm:flex-row gap-2"
          >
            {msg.metadata.suggested_actions.map((action: any, idx: number) => (
              <button
                key={idx}
                onClick={() => {
                  if (action.action === 'navigate_outreach') {
                    window.dispatchEvent(new CustomEvent('navigate-outreach'));
                  } else {
                    // Quick-inject this exact phrase into input for Jarvis to run
                    window.dispatchEvent(new CustomEvent('open-jarvis', { detail: { prompt: action.action } }));
                  }
                }}
                className={`flex-1 flex items-center justify-center px-4 py-2 text-xs font-semibold rounded-xl border transition-all ${
                  isDark 
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20 hover:border-emerald-400'
                    : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100 hover:border-emerald-300'
                }`}
              >
                {action.label}
              </button>
            ))}
          </motion.div>
        )}
        
        {/* Agent badge */}
        {!isUser && msg.agent_used && msg.agent_used !== 'jarvis' && (
          <div className={`mt-2 inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full ${
            isDark ? 'bg-emerald-500/10 text-emerald-400' : 'bg-emerald-100 text-emerald-700'
          }`}>
            <Zap className="w-2.5 h-2.5" />
            {msg.agent_used === 'marketing_agent' ? '📣 Marketing Agent' : msg.agent_used}
          </div>
        )}
      </div>
    </motion.div>
  );
};


// =============================================================================
// TYPING INDICATOR
// =============================================================================

const TypingIndicator: React.FC<{ theme: string }> = ({ theme }) => (
  <motion.div
    initial={{ opacity: 0, y: 10 }}
    animate={{ opacity: 1, y: 0 }}
    className="flex gap-2.5 mb-4"
  >
    <div className="w-7 h-7 rounded-full bg-gradient-to-br from-emerald-400 to-cyan-500 flex items-center justify-center shadow-[0_0_12px_rgba(0,220,130,0.3)] shrink-0">
      <Bot className="w-3.5 h-3.5 text-white" />
    </div>
    <div className={`rounded-2xl rounded-bl-md px-1 py-1 flex items-center ${
      theme === 'dark' ? 'bg-white/[0.07] border border-white/[0.08]' : 'bg-gray-100 border border-gray-200'
    }`}>
      <div className="scale-75 origin-left -my-2 -mx-2">
        <PremiumLoader theme={theme as 'dark' | 'light'} />
      </div>
    </div>
  </motion.div>
);


// =============================================================================
// MAIN JARVIS WIDGET
// =============================================================================

const JarvisWidget: React.FC<JarvisWidgetProps> = ({ userId, theme }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [hasNewMessage, setHasNewMessage] = useState(false);
  
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isDark = theme === 'dark';

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Focus input when opened
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 200);
    }
  }, [isOpen]);

  // Listen for external open events (e.g. from AiWorkforce Lead Gen Agent)
  useEffect(() => {
    const handleOpenJarvis = (e: Event) => {
      const customEvent = e as CustomEvent;
      setIsOpen(true);
      if (customEvent.detail?.prompt) {
        setInput(customEvent.detail.prompt);
        setHasNewMessage(false);
        // Focus the input a tiny bit after opening
        setTimeout(() => inputRef.current?.focus(), 200);
      }
    };

    window.addEventListener('open-jarvis', handleOpenJarvis);
    return () => window.removeEventListener('open-jarvis', handleOpenJarvis);
  }, []);

  // Load conversations on mount
  useEffect(() => {
    if (userId) {
      fetchConversations(userId).then(setConversations).catch(() => {});
    }
  }, [userId]);

  const handleSend = useCallback(async () => {
    const msg = input.trim();
    if (!msg || isLoading) return;

    setInput('');
    setHasNewMessage(false);

    // Add user message
    const userMsg: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: msg,
      timestamp: new Date(),
    };
    setMessages(prev => [...prev, userMsg]);
    setIsLoading(true);

    try {
      const data = await sendToJarvis(userId, msg, conversationId);
      
      // Set conversation ID if new
      if (!conversationId && data.conversation_id) {
        setConversationId(data.conversation_id);
      }

      // Add Jarvis response
      const jarvisMsg: Message = {
        id: Date.now().toString() + '-jarvis',
        role: 'assistant',
        content: data.response,
        agent_used: data.agent_used,
        intent: data.intent,
        timestamp: new Date(),
        metadata: data.metadata,
      };
      setMessages(prev => [...prev, jarvisMsg]);
    } catch (err: any) {
      const errorMsg: Message = {
        id: Date.now().toString() + '-error',
        role: 'assistant',
        content: "Sorry, I couldn't connect to the server. Make sure the backend is running! 🔧",
        timestamp: new Date(),
      };
      setMessages(prev => [...prev, errorMsg]);
    } finally {
      setIsLoading(false);
    }
  }, [input, isLoading, userId, conversationId]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleQuickAction = (prompt: string) => {
    setInput(prompt);
    inputRef.current?.focus();
  };

  const startNewConversation = () => {
    setConversationId(null);
    setMessages([]);
    setShowHistory(false);
  };

  const loadConversation = async (conv: Conversation) => {
    setConversationId(conv.id);
    setShowHistory(false);
    setIsLoading(true);
    try {
      const msgs = await fetchMessages(userId, conv.id);
      setMessages(msgs.map((m: any) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        agent_used: m.agent_used,
        intent: m.intent,
        timestamp: new Date(m.created_at),
        metadata: m.metadata ? JSON.parse(m.metadata) : {},
      })));
    } catch (e) {
      console.error('Failed to load conversation', e);
    }
    setIsLoading(false);
  };

  // Panel dimensions
  const panelWidth = isExpanded ? 'w-[600px]' : 'w-[400px]';
  const panelHeight = isExpanded ? 'h-[80vh]' : 'h-[600px]';

  return (
    <>
      {/* ============ FLOATING ORB BUTTON ============ */}
      <AnimatePresence>
        {!isOpen && (
          <motion.button
            initial={{ scale: 0, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0, opacity: 0 }}
            whileHover={{ scale: 1.1 }}
            whileTap={{ scale: 0.9 }}
            onClick={() => { setIsOpen(true); setHasNewMessage(false); }}
            className="fixed bottom-6 right-6 z-[9999] w-14 h-14 rounded-full 
              bg-gradient-to-br from-emerald-400 via-emerald-500 to-cyan-500
              shadow-[0_0_30px_rgba(0,220,130,0.4),0_8px_32px_rgba(0,0,0,0.3)]
              flex items-center justify-center
              hover:shadow-[0_0_40px_rgba(0,220,130,0.6),0_8px_32px_rgba(0,0,0,0.3)]
              transition-shadow duration-300 group"
            aria-label="Open Jarvis"
          >
            {/* Pulse ring */}
            <div className="absolute inset-0 rounded-full bg-emerald-400/30 animate-ping" />
            
            {/* Icon */}
            <Bot className="w-6 h-6 text-white relative z-10 group-hover:rotate-12 transition-transform" />
            
            {/* Notification dot */}
            {hasNewMessage && (
              <div className="absolute -top-1 -right-1 w-4 h-4 bg-red-500 rounded-full border-2 border-white dark:border-gray-900 z-20" />
            )}
          </motion.button>
        )}
      </AnimatePresence>

      {/* ============ CHAT PANEL ============ */}
      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: 20, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 20, scale: 0.95 }}
            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
            className={`fixed bottom-6 right-6 z-[9999] ${panelWidth} ${panelHeight} max-h-[90vh] max-w-[95vw]
              rounded-2xl overflow-hidden flex flex-col
              ${isDark 
                ? 'bg-[#0a0a12]/95 border border-white/[0.08]' 
                : 'bg-white/95 border border-gray-200'
              }
              backdrop-blur-xl shadow-[0_0_60px_rgba(0,0,0,0.3),0_0_40px_rgba(0,220,130,0.15)]`}
          >
            {/* ====== HEADER ====== */}
            <div className={`flex items-center justify-between px-4 py-3 shrink-0 ${
              isDark 
                ? 'bg-gradient-to-r from-emerald-500/10 to-cyan-500/5 border-b border-white/[0.06]' 
                : 'bg-gradient-to-r from-emerald-50 to-cyan-50 border-b border-gray-200'
            }`}>
              <div className="flex items-center gap-3">
                <div className="relative">
                  <div className="w-8 h-8 rounded-full bg-gradient-to-br from-emerald-400 to-cyan-500 flex items-center justify-center shadow-[0_0_15px_rgba(0,220,130,0.3)]">
                    <Bot className="w-4 h-4 text-white" />
                  </div>
                  {/* Online indicator */}
                  <div className="absolute -bottom-0.5 -right-0.5 w-3 h-3 bg-emerald-400 rounded-full border-2 border-white dark:border-[#0a0a12]" />
                </div>
                <div>
                  <h3 className={`font-bold text-sm ${isDark ? 'text-white' : 'text-gray-900'}`}>
                    Jarvis
                  </h3>
                  <p className={`text-[10px] ${isDark ? 'text-emerald-400/80' : 'text-emerald-600'}`}>
                    ⚡ Online · Your AI Chief of Staff
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-1">
                {/* New chat */}
                <button
                  onClick={startNewConversation}
                  className={`p-1.5 rounded-lg transition-colors ${isDark ? 'hover:bg-white/10 text-gray-400' : 'hover:bg-gray-100 text-gray-500'}`}
                  title="New conversation"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
                {/* Expand */}
                <button
                  onClick={() => setIsExpanded(!isExpanded)}
                  className={`p-1.5 rounded-lg transition-colors ${isDark ? 'hover:bg-white/10 text-gray-400' : 'hover:bg-gray-100 text-gray-500'}`}
                  title={isExpanded ? 'Minimize' : 'Expand'}
                >
                  {isExpanded 
                    ? <Minimize2 className="w-3.5 h-3.5" /> 
                    : <Maximize2 className="w-3.5 h-3.5" />
                  }
                </button>
                {/* Close */}
                <button
                  onClick={() => setIsOpen(false)}
                  className={`p-1.5 rounded-lg transition-colors ${isDark ? 'hover:bg-white/10 text-gray-400' : 'hover:bg-gray-100 text-gray-500'}`}
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* ====== MESSAGES AREA ====== */}
            <div className="flex-1 overflow-y-auto px-4 py-4 space-y-1 scrollbar-thin scrollbar-thumb-gray-700 scrollbar-track-transparent">
              {/* Welcome message if empty */}
              {messages.length === 0 && !showHistory && (
                <motion.div
                  initial={{ opacity: 0, y: 20 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="flex flex-col items-center justify-center h-full py-8 text-center"
                >
                  <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-emerald-400/20 to-cyan-500/20 flex items-center justify-center mb-4">
                    <Sparkles className={`w-8 h-8 ${isDark ? 'text-emerald-400' : 'text-emerald-500'}`} />
                  </div>
                  <h3 className={`text-lg font-bold mb-2 ${isDark ? 'text-white' : 'text-gray-900'}`}>
                    Hey! I'm Jarvis 👋
                  </h3>
                  <p className={`text-sm max-w-[280px] mb-6 ${isDark ? 'text-gray-400' : 'text-gray-500'}`}>
                    Your AI Chief of Staff. I can generate content, answer strategy questions, 
                    and run your startup operations.
                  </p>
                  
                  {/* Quick actions */}
                  <div className="grid grid-cols-2 gap-2 w-full max-w-[320px]">
                    {QUICK_ACTIONS.map((action, i) => (
                      <button
                        key={i}
                        onClick={() => handleQuickAction(action.prompt)}
                        className={`text-left text-xs px-3 py-2.5 rounded-xl border transition-all hover:scale-[1.02] ${
                          isDark
                            ? 'bg-white/[0.04] border-white/[0.08] text-gray-300 hover:bg-white/[0.08] hover:border-emerald-500/30'
                            : 'bg-gray-50 border-gray-200 text-gray-600 hover:bg-emerald-50 hover:border-emerald-300'
                        }`}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>

                  {/* Past conversations */}
                  {conversations.length > 0 && (
                    <button
                      onClick={() => setShowHistory(!showHistory)}
                      className={`mt-4 text-xs flex items-center gap-1 ${
                        isDark ? 'text-gray-500 hover:text-gray-300' : 'text-gray-400 hover:text-gray-600'
                      } transition-colors`}
                    >
                      <MessageSquare className="w-3 h-3" />
                      {conversations.length} past conversation{conversations.length !== 1 ? 's' : ''}
                      <ChevronDown className={`w-3 h-3 transition-transform ${showHistory ? 'rotate-180' : ''}`} />
                    </button>
                  )}

                  {/* History list */}
                  <AnimatePresence>
                    {showHistory && (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: 'auto', opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        className="w-full mt-3 space-y-1.5 overflow-hidden"
                      >
                        {conversations.slice(0, 5).map((conv) => (
                          <button
                            key={conv.id}
                            onClick={() => loadConversation(conv)}
                            className={`w-full text-left px-3 py-2 rounded-lg text-xs transition-colors flex items-center justify-between ${
                              isDark
                                ? 'bg-white/[0.03] hover:bg-white/[0.08] text-gray-300'
                                : 'bg-gray-50 hover:bg-gray-100 text-gray-600'
                            }`}
                          >
                            <span className="truncate flex-1">{conv.title}</span>
                            <span className={`text-[10px] ml-2 ${isDark ? 'text-gray-600' : 'text-gray-400'}`}>
                              {conv.message_count} msgs
                            </span>
                          </button>
                        ))}
                      </motion.div>
                    )}
                  </AnimatePresence>
                </motion.div>
              )}

              {/* Message bubbles */}
              {messages.map((msg) => (
                <MessageBubble key={msg.id} msg={msg} theme={theme} />
              ))}

              {/* Typing indicator */}
              {isLoading && <TypingIndicator theme={theme} />}

              <div ref={messagesEndRef} />
            </div>

            {/* ====== INPUT AREA ====== */}
            <div className={`shrink-0 p-3 border-t ${
              isDark ? 'border-white/[0.06] bg-black/30' : 'border-gray-200 bg-gray-50/50'
            }`}>
              <div className={`flex items-end gap-2 rounded-xl px-3 py-2 ${
                isDark 
                  ? 'bg-white/[0.06] border border-white/[0.08] focus-within:border-emerald-500/40' 
                  : 'bg-white border border-gray-200 focus-within:border-emerald-400'
              } transition-colors`}>
                <textarea
                  ref={inputRef}
                  value={input}
                  onChange={e => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Ask Jarvis anything..."
                  rows={1}
                  className={`flex-1 bg-transparent resize-none text-sm outline-none py-1 max-h-24 ${
                    isDark ? 'text-white placeholder-gray-500' : 'text-gray-900 placeholder-gray-400'
                  }`}
                  style={{ fieldSizing: 'content' } as React.CSSProperties}
                />
                <button
                  onClick={handleSend}
                  disabled={!input.trim() || isLoading}
                  className={`p-2 rounded-lg transition-all ${
                    input.trim() && !isLoading
                      ? 'bg-gradient-to-r from-emerald-500 to-cyan-500 text-white shadow-[0_0_15px_rgba(0,220,130,0.3)] hover:shadow-[0_0_20px_rgba(0,220,130,0.5)]'
                      : isDark 
                        ? 'bg-white/5 text-gray-600' 
                        : 'bg-gray-100 text-gray-300'
                  }`}
                >
                  {isLoading 
                    ? <Loader2 className="w-4 h-4 animate-spin" /> 
                    : <Send className="w-4 h-4" />
                  }
                </button>
              </div>
              <p className={`text-[10px] text-center mt-1.5 ${isDark ? 'text-gray-600' : 'text-gray-400'}`}>
                Jarvis · FounderOS AI Chief of Staff
              </p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
};

export default JarvisWidget;
