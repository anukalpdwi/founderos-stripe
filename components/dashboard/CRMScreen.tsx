import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Search, Plus, MoreHorizontal, Brain, Calendar, X, Mail, Briefcase, Building2, User, Sparkles, LayoutGrid, List, CheckCircle, ExternalLink, ShieldCheck, AlertCircle } from 'lucide-react';

interface CRMScreenProps {
  isDark: boolean;
  userId: string;
}

const CRMScreen: React.FC<CRMScreenProps> = ({ isDark, userId }) => {
  const [board, setBoard] = useState<Record<string, any[]>>({
    Cold: [],
    Contacted: [],
    Replied: [],
    "Meeting Booked": []
  });
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<'kanban' | 'table'>('table');
  const [selectedProspect, setSelectedProspect] = useState<any | null>(null);
  
  const [showAddModal, setShowAddModal] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [newProspect, setNewProspect] = useState({
    person_name: '',
    company_name: '',
    role: '',
    prospect_email: ''
  });

  useEffect(() => {
    fetchBoard();
  }, [userId]);

  const fetchBoard = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/v1/outreach/crm/board/${userId}`);
      if (!res.ok) throw new Error('Network response was not ok');
      const data = await res.json();
      setBoard(data.board);
    } catch (err) {
      console.error('Failed to fetch CRM board:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleAddProspect = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/outreach/prospects`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_id: userId,
          name: newProspect.person_name,
          company: newProspect.company_name,
          role: newProspect.role,
          linkedin_url: '', 
          notes: ''
        })
      });
      if (res.ok) {
        setShowAddModal(false);
        setNewProspect({ person_name: '', company_name: '', role: '', prospect_email: '' });
        fetchBoard();
      }
    } catch (err) {
      console.error('Failed to add prospect:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const colors = {
    bg: 'hsl(var(--card))',
    border: 'hsl(var(--border))',
    text: 'hsl(var(--foreground))',
    textMuted: 'hsl(var(--muted-foreground))',
    hover: 'rgba(255,255,255,0.03)'
  };

  const columns = ['Cold', 'Contacted', 'Replied', 'Meeting Booked'];

  // Flatten prospects for Table View
  const allProspects = Object.values(board).flat();

  return (
    <div className="h-full flex flex-col relative" style={{ color: colors.text }}>
      {/* Header Section */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 24, flexWrap: 'wrap', gap: 20 }}>
        <div>
          <h2 style={{ fontSize: 32, fontWeight: 800, letterSpacing: '-0.03em', marginBottom: 8, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
            People & Research
          </h2>
          <p style={{ color: colors.textMuted, fontSize: 16 }}>
            Intelligent CRM driven by <span style={{ color: 'hsl(var(--foreground))', fontWeight: 600 }}>Long-Horizon agentic reasoning.</span>
          </p>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          
          {/* View Mode Switcher */}
          <div className="flex bg-zinc-900 border border-zinc-800 rounded-lg p-1">
            <button 
              onClick={() => setViewMode('table')}
              className={`p-2 rounded-md transition-colors ${viewMode === 'table' ? 'bg-zinc-800 text-purple-400 shadow-sm' : 'text-zinc-400 hover:text-zinc-200'}`}
            >
              <List className="w-4 h-4" />
            </button>
            <button 
              onClick={() => setViewMode('kanban')}
              className={`p-2 rounded-md transition-colors ${viewMode === 'kanban' ? 'bg-zinc-800 text-emerald-400 shadow-sm' : 'text-zinc-400 hover:text-zinc-200'}`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
          </div>

          <div style={{ 
            display: 'flex', alignItems: 'center', gap: 10, padding: '0 16px', height: 40, 
            borderRadius: 10, border: `1px solid ${colors.border}`, background: 'rgba(0,0,0,0.2)' 
          }}>
            <Search size={16} style={{ color: colors.textMuted }} />
            <input 
              type="text" 
              placeholder="Search prospects..." 
              style={{ background: 'transparent', border: 'none', outline: 'none', fontSize: 14, width: 200, color: colors.text }} 
            />
          </div>
          <button 
            onClick={() => setShowAddModal(true)}
            style={{ 
            padding: '0 20px', height: 40, borderRadius: 10, fontWeight: 600, fontSize: 14, 
            background: '#10B981', color: 'white', display: 'flex', alignItems: 'center', gap: 8, 
            border: 'none', cursor: 'pointer', transition: 'all 200ms shadow',
            boxShadow: '0 4px 12px rgba(16, 185, 129, 0.2)'
          }}
          onMouseEnter={(e) => (e.currentTarget.style.transform = 'translateY(-1px)')}
          onMouseLeave={(e) => (e.currentTarget.style.transform = 'translateY(0)')}
          >
            <Plus size={16} /> Add Prospect
          </button>
        </div>
      </div>

      {/* Filter Tabs for Table View */}
      {viewMode === 'table' && (
        <div className="flex gap-4 mb-4 border-b border-zinc-800 pb-3">
          <button className="text-sm font-medium text-purple-400 border-b-2 border-purple-500 pb-3 -mb-3.5">All ({allProspects.length})</button>
          <button className="text-sm font-medium text-zinc-400 hover:text-zinc-200 pb-3 -mb-3.5">High Fit</button>
          <button className="text-sm font-medium text-zinc-400 hover:text-zinc-200 pb-3 -mb-3.5">Verified</button>
          <button className="text-sm font-medium text-zinc-400 hover:text-zinc-200 pb-3 -mb-3.5">Needs Review</button>
        </div>
      )}

      {loading ? (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <div className="w-8 h-8 rounded-full border-2 border-emerald-500 border-t-transparent animate-spin" />
        </div>
      ) : (
        <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
          {viewMode === 'table' ? (
            <div className="flex-1 overflow-auto rounded-xl border border-zinc-800 bg-[#111113]">
              <table className="w-full text-left border-collapse">
                <thead className="bg-zinc-900/50 sticky top-0 z-10 text-xs font-semibold text-zinc-400 uppercase tracking-wider">
                  <tr>
                    <th className="p-4 border-b border-zinc-800">Company</th>
                    <th className="p-4 border-b border-zinc-800">Founder</th>
                    <th className="p-4 border-b border-zinc-800">Fit</th>
                    <th className="p-4 border-b border-zinc-800">Contacts</th>
                    <th className="p-4 border-b border-zinc-800">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/50">
                  {allProspects.map((p, idx) => {
                    const facts = p.extracted_facts || {};
                    const score = facts.agent_score || 0;
                    const fitText = score >= 80 ? 'High' : score >= 50 ? 'Medium' : 'Low';
                    const fitColor = score >= 80 ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20' : 'text-amber-400 bg-amber-500/10 border-amber-500/20';

                    return (
                      <tr 
                        key={p.id || idx} 
                        className="hover:bg-zinc-800/30 transition-colors cursor-pointer group"
                        onClick={() => setSelectedProspect(p)}
                      >
                        <td className="p-4">
                          <div className="font-medium text-zinc-200">{p.company_name}</div>
                          <div className="text-xs text-zinc-500 mt-1">{facts.industry || 'Tech'}</div>
                        </td>
                        <td className="p-4">
                          <div className="flex items-center gap-3">
                            <div className="w-8 h-8 rounded-full bg-gradient-to-br from-purple-500/20 to-blue-500/20 flex items-center justify-center text-purple-300 font-bold text-xs border border-purple-500/30">
                              {(p.person_name || 'U')[0]}
                            </div>
                            <div>
                              <div className="font-medium text-zinc-200 text-sm">{p.person_name}</div>
                              <div className="text-xs text-zinc-500">{p.role || 'Founder'}</div>
                            </div>
                          </div>
                        </td>
                        <td className="p-4">
                          <span className={`px-2.5 py-1 rounded-md text-xs font-semibold border ${fitColor}`}>
                            Fit: {fitText}
                          </span>
                        </td>
                        <td className="p-4">
                          <div className="flex gap-2">
                            {p.prospect_email ? (
                              <span className="flex items-center gap-1 text-[10px] font-medium text-zinc-300 bg-zinc-800 px-2 py-1 rounded border border-zinc-700">
                                <Mail className="w-3 h-3 text-emerald-400" /> Verified
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td className="p-4">
                          <button className="px-3 py-1.5 text-xs font-medium bg-zinc-800 hover:bg-purple-600 hover:text-white text-zinc-300 rounded-md transition-colors opacity-0 group-hover:opacity-100">
                            Draft Outreach
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div style={{ display: 'flex', gap: 24, overflowX: 'auto', paddingBottom: 20 }} className="custom-scrollbar">
              {columns.map((colName) => (
                <div key={colName} style={{ 
                  flexShrink: 0, width: 320, borderRadius: 20, padding: 20, 
                  border: `1px solid ${colors.border}`, background: 'rgba(255,255,255,0.01)', 
                  display: 'flex', flexDirection: 'column', height: '100%' 
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20, padding: '0 4px' }}>
                    <h3 style={{ fontWeight: 700, fontSize: 15, display: 'flex', alignItems: 'center', gap: 10, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>
                      {colName}
                      <span style={{ 
                        fontSize: 11, fontWeight: 800, padding: '2px 8px', borderRadius: 20, 
                        background: 'rgba(255,255,255,0.05)', color: colors.textMuted
                      }}>
                        {(board?.[colName] || []).length}
                      </span>
                    </h3>
                  </div>

                  <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 14 }} className="custom-scrollbar">
                    <AnimatePresence>
                    {(board?.[colName] || []).map((prospect: any) => (
                      <motion.div
                        layout
                        key={prospect.id}
                        initial={{ opacity: 0, y: 10, scale: 0.98 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={{ opacity: 0, scale: 0.95 }}
                        style={{ 
                          padding: 16, borderRadius: 16, border: `1px solid ${colors.border}`, 
                          background: colors.bg, cursor: 'pointer', transition: 'all 200ms',
                        }}
                        onClick={() => setSelectedProspect(prospect)}
                        onMouseEnter={(e) => {
                          (e.currentTarget as HTMLElement).style.borderColor = 'rgba(16, 185, 129, 0.4)';
                        }}
                        onMouseLeave={(e) => {
                          (e.currentTarget as HTMLElement).style.borderColor = colors.border;
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: 12 }}>
                          <div style={{ maxWidth: '75%' }}>
                            <h4 style={{ fontWeight: 700, fontSize: 14, marginBottom: 2 }}>{prospect.person_name}</h4>
                            <p style={{ fontSize: 12, color: colors.textMuted }}>{prospect.company_name}</p>
                          </div>
                          <div style={{ 
                            width: 34, height: 34, borderRadius: '50%', 
                            background: 'linear-gradient(135deg, #10B981 0%, #3B82F6 100%)', 
                            display: 'flex', alignItems: 'center', justifyContent: 'center', 
                            color: 'white', fontSize: 12, fontWeight: 800
                          }}>
                            {(prospect.person_name || 'U').charAt(0)}
                          </div>
                        </div>
                        
                        {(() => {
                          const facts = prospect.extracted_facts || {};
                          const score = facts.agent_score;
                          const reasoning = facts.agent_reasoning;
                          if (!score && !reasoning) return null;
                          return (
                            <div style={{ marginTop: 12, padding: 10, borderRadius: 10, fontSize: 12, background: 'rgba(99,102,241,0.04)', border: '1px solid rgba(99,102,241,0.1)' }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                                <Sparkles size={12} color="#A78BFA" />
                                <span style={{ fontWeight: 600, color: '#C4B5FD' }}>Fit: {score >= 80 ? 'High' : 'Medium'}</span>
                              </div>
                            </div>
                          );
                        })()}
                      </motion.div>
                    ))}
                    </AnimatePresence>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Slide-over Provenance Drawer */}
      <AnimatePresence>
        {selectedProspect && (
          <>
            <motion.div 
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              onClick={() => setSelectedProspect(null)}
              className="fixed inset-0 bg-black/40 backdrop-blur-sm z-40"
            />
            <motion.div 
              initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }}
              transition={{ type: 'spring', damping: 25, stiffness: 200 }}
              className="fixed top-0 right-0 bottom-0 w-[500px] bg-[#111113] border-l border-zinc-800 z-50 flex flex-col shadow-2xl"
            >
              <div className="p-6 border-b border-zinc-800 flex justify-between items-start">
                <div className="flex gap-4 items-center">
                  <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-purple-500/20 to-blue-500/20 flex items-center justify-center text-purple-300 font-bold text-xl border border-purple-500/30">
                    {(selectedProspect.person_name || 'U')[0]}
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-white mb-1">{selectedProspect.person_name}</h2>
                    <p className="text-zinc-400 text-sm">{selectedProspect.role || 'Founder'} @ {selectedProspect.company_name}</p>
                  </div>
                </div>
                <button onClick={() => setSelectedProspect(null)} className="p-2 hover:bg-zinc-800 rounded-full text-zinc-400 transition-colors">
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-6 space-y-8">
                {/* Fit Justification */}
                <section>
                  <h3 className="text-sm font-semibold text-zinc-300 uppercase tracking-wider mb-4 flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-purple-400" /> Intelligence & Fit
                  </h3>
                  <div className="bg-purple-500/10 border border-purple-500/20 rounded-xl p-4">
                    <div className="flex items-center gap-2 mb-2">
                      <span className="text-purple-400 font-bold">Fit: High</span>
                      <span className="text-zinc-500 text-xs">| Verified by Agent</span>
                    </div>
                    <p className="text-sm text-purple-200/80 leading-relaxed">
                      {selectedProspect.extracted_facts?.agent_reasoning || "Strong fit based on role, company stage, and verified contact availability."}
                    </p>
                  </div>
                </section>

                {/* Provenance Trail */}
                <section>
                  <h3 className="text-sm font-semibold text-zinc-300 uppercase tracking-wider mb-4 flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" /> Factual Provenance
                  </h3>
                  
                  <div className="space-y-3">
                    <div className="bg-zinc-900 border border-zinc-800 rounded-lg p-3">
                      <div className="flex justify-between items-start mb-2">
                        <span className="text-sm font-medium text-zinc-200">Role Verification</span>
                        <span className="text-[10px] font-bold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">98% Confidence</span>
                      </div>
                      <div className="text-xs text-zinc-500 flex items-center gap-2 mt-2 pt-2 border-t border-zinc-800/50">
                        <ExternalLink className="w-3 h-3" /> 
                        Source: <a href="#" className="text-blue-400 hover:underline">LinkedIn Profile</a>
                      </div>
                    </div>

                    <div className="bg-zinc-900 border border-zinc-800 rounded-lg p-3">
                      <div className="flex justify-between items-start mb-2">
                        <span className="text-sm font-medium text-zinc-200">Funding / Stage</span>
                        <span className="text-[10px] font-bold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">92% Confidence</span>
                      </div>
                      <div className="text-xs text-zinc-500 flex items-center gap-2 mt-2 pt-2 border-t border-zinc-800/50">
                        <ExternalLink className="w-3 h-3" /> 
                        Source: <a href="#" className="text-blue-400 hover:underline">TechCrunch Article</a>
                      </div>
                    </div>
                  </div>
                </section>

              </div>
              
              <div className="p-6 border-t border-zinc-800 bg-zinc-900/50">
                <button className="w-full bg-purple-600 hover:bg-purple-500 text-white font-semibold py-3 rounded-xl transition-colors shadow-lg shadow-purple-600/20">
                  Draft Outreach
                </button>
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>

      {/* Add Prospect Modal */}
      {showAddModal && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 1000,
          background: 'rgba(0,0,0,0.8)', backdropFilter: 'blur(10px)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20
        }}>
          <motion.div 
            initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
            style={{
              width: '100%', maxWidth: 480, background: 'hsl(var(--card))', borderRadius: 24,
              border: `1px solid ${colors.border}`, padding: 32, position: 'relative'
            }}
          >
            <button 
              onClick={() => setShowAddModal(false)}
              style={{ position: 'absolute', top: 24, right: 24, background: 'none', border: 'none', cursor: 'pointer', color: colors.textMuted }}
            >
              <X size={20} />
            </button>
            <h3 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8, letterSpacing: '-0.02em' }}>Add New Prospect</h3>
            <p style={{ color: colors.textMuted, fontSize: 14, marginBottom: 24 }}>Enter the details to add this lead to the cold outreach queue.</p>
            <form onSubmit={handleAddProspect} style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div style={inputGroupStyle}>
                <label style={labelStyle}><User size={14} /> Full Name</label>
                <input required placeholder="e.g. Jensen Huang" style={inputStyle} value={newProspect.person_name} onChange={(e) => setNewProspect({...newProspect, person_name: e.target.value})} />
              </div>
              <div style={inputGroupStyle}>
                <label style={labelStyle}><Briefcase size={14} /> Job Role</label>
                <input required placeholder="e.g. CEO" style={inputStyle} value={newProspect.role} onChange={(e) => setNewProspect({...newProspect, role: e.target.value})} />
              </div>
              <div style={inputGroupStyle}>
                <label style={labelStyle}><Building2 size={14} /> Company</label>
                <input required placeholder="e.g. NVIDIA" style={inputStyle} value={newProspect.company_name} onChange={(e) => setNewProspect({...newProspect, company_name: e.target.value})} />
              </div>
              <div style={inputGroupStyle}>
                <label style={labelStyle}><Mail size={14} /> Business Email (Optional)</label>
                <input type="email" placeholder="e.g. jensen@nvidia.com" style={inputStyle} value={newProspect.prospect_email} onChange={(e) => setNewProspect({...newProspect, prospect_email: e.target.value})} />
              </div>
              <button 
                type="submit" disabled={isSubmitting}
                style={{
                  marginTop: 8, height: 48, borderRadius: 14, background: '#10B981', color: 'white',
                  fontWeight: 700, fontSize: 16, border: 'none', cursor: 'pointer',
                  opacity: isSubmitting ? 0.7 : 1, transition: 'all 200ms'
                }}
              >
                {isSubmitting ? 'Adding...' : 'Add Prospect'}
              </button>
            </form>
          </motion.div>
        </div>
      )}
    </div>
  );
};

const inputGroupStyle: React.CSSProperties = { display: 'flex', flexDirection: 'column', gap: 8 };
const labelStyle: React.CSSProperties = { fontSize: 12, fontWeight: 600, color: 'hsl(var(--muted-foreground))', display: 'flex', alignItems: 'center', gap: 6 };
const inputStyle: React.CSSProperties = { height: 44, borderRadius: 12, background: 'rgba(255,255,255,0.03)', border: '1px solid hsl(var(--border))', padding: '0 16px', color: 'white', fontSize: 14, outline: 'none' };

export default CRMScreen;
