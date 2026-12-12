import React from 'react';
import { Target, Search, FileText, CheckCircle, Mail, ExternalLink, Download } from 'lucide-react';

interface ProspectPreview {
  name: string;
  company: string;
  role: string;
  fit_justification: string;
  evidence: string[];
}

interface RecipientPreview {
  name: string;
  company: string;
  role: string;
  channel: string;
  fit_justification: string;
}

interface ArtifactMetadata {
  artifact_type: 'prospects' | 'outreach';
  task_id: string;
  stats: Record<string, number | string>;
  top_prospects?: ProspectPreview[];
  recipients?: RecipientPreview[];
  actions: { label: string; action: string }[];
}

interface ArtifactCardProps {
  metadata: ArtifactMetadata;
  onActionClick: (action: string) => void;
}

export const ArtifactCard: React.FC<ArtifactCardProps> = ({ metadata, onActionClick }) => {
  const isProspects = metadata.artifact_type === 'prospects';

  const renderProspects = () => (
    <div className="space-y-4">
      <div className="flex items-center gap-3 text-purple-400 mb-2 border-b border-zinc-800 pb-3">
        <Search className="w-5 h-5" />
        <h3 className="font-semibold text-zinc-100">Task {metadata.task_id}: AI Startup Research</h3>
      </div>
      
      {/* Metric Pills */}
      <div className="flex flex-wrap gap-2">
        <div className="bg-zinc-800/60 px-3 py-1.5 rounded-full text-xs font-medium text-zinc-300 border border-zinc-700/50">
          <span className="text-purple-400 font-bold">{metadata.stats.total_found}</span> Discovered
        </div>
        <div className="bg-emerald-500/10 px-3 py-1.5 rounded-full text-xs font-medium text-emerald-400 border border-emerald-500/20 flex items-center gap-1.5">
          <CheckCircle className="w-3.5 h-3.5" />
          <span><span className="font-bold">{metadata.stats.verified_count}</span> Verified</span>
        </div>
        <div className="bg-blue-500/10 px-3 py-1.5 rounded-full text-xs font-medium text-blue-400 border border-blue-500/20">
          <span className="font-bold">{metadata.stats.outreach_ready}</span> Outreach-Ready
        </div>
      </div>

      {/* Top Prospects Preview */}
      <div className="mt-4 bg-zinc-900/50 rounded-lg border border-zinc-800 overflow-hidden">
        <div className="px-4 py-2 bg-zinc-800/30 text-xs font-medium text-zinc-400 uppercase tracking-wider">
          Top Verified Prospects
        </div>
        <div className="divide-y divide-zinc-800">
          {metadata.top_prospects?.map((p, idx) => (
            <div key={idx} className="p-3 hover:bg-zinc-800/30 transition-colors">
              <div className="flex items-start justify-between">
                <div>
                  <div className="font-medium text-zinc-200 text-sm">{p.name} <span className="text-zinc-500 font-normal">· {p.role}</span></div>
                  <div className="text-xs text-zinc-400 mt-0.5">{p.company}</div>
                </div>
                <div className="text-[10px] px-2 py-1 bg-green-500/10 text-green-400 rounded-md border border-green-500/20 max-w-[150px] truncate" title={p.fit_justification}>
                  {p.fit_justification}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );

  const renderOutreach = () => (
    <div className="space-y-4">
      <div className="flex items-center gap-3 text-blue-400 mb-2 border-b border-zinc-800 pb-3">
        <Mail className="w-5 h-5" />
        <h3 className="font-semibold text-zinc-100">Task {metadata.task_id}: Outreach Campaign</h3>
      </div>
      
      {/* Metric Pills */}
      <div className="flex flex-wrap gap-2">
        <div className="bg-zinc-800/60 px-3 py-1.5 rounded-full text-xs font-medium text-zinc-300 border border-zinc-700/50">
          <span className="text-blue-400 font-bold">{metadata.stats.drafts_count}</span> Drafts Ready
        </div>
        <div className="bg-indigo-500/10 px-3 py-1.5 rounded-full text-xs font-medium text-indigo-400 border border-indigo-500/20">
          <span className="font-bold">{metadata.stats.emails_count}</span> Emails
        </div>
        <div className="bg-cyan-500/10 px-3 py-1.5 rounded-full text-xs font-medium text-cyan-400 border border-cyan-500/20">
          <span className="font-bold">{metadata.stats.linkedin_count}</span> LinkedIn
        </div>
        <div className="bg-green-500/10 px-3 py-1.5 rounded-full text-xs font-medium text-green-400 border border-green-500/20 flex items-center gap-1.5">
          <Target className="w-3.5 h-3.5" />
          <span>Avg Fit {metadata.stats.avg_fit}</span>
        </div>
      </div>

      {/* Recipients Preview */}
      <div className="mt-4 bg-zinc-900/50 rounded-lg border border-zinc-800 overflow-hidden">
        <div className="px-4 py-2 bg-zinc-800/30 text-xs font-medium text-zinc-400 uppercase tracking-wider">
          Campaign Recipients
        </div>
        <div className="divide-y divide-zinc-800 max-h-48 overflow-y-auto">
          {metadata.recipients?.map((r, idx) => (
            <div key={idx} className="p-3 hover:bg-zinc-800/30 transition-colors flex justify-between items-center">
              <div>
                <div className="font-medium text-zinc-200 text-sm">{r.name}</div>
                <div className="text-xs text-zinc-500">{r.role} @ {r.company}</div>
              </div>
              <div className={`text-[10px] px-2 py-1 rounded font-medium ${r.channel === 'Email' ? 'bg-indigo-500/10 text-indigo-400 border border-indigo-500/20' : 'bg-cyan-500/10 text-cyan-400 border border-cyan-500/20'}`}>
                {r.channel}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );

  return (
    <div className="w-full max-w-2xl bg-[#111113] border border-zinc-800/80 rounded-xl shadow-xl overflow-hidden mt-4">
      <div className="p-5">
        {isProspects ? renderProspects() : renderOutreach()}
      </div>
      
      {/* Workspace Actions Footer */}
      <div className="bg-zinc-900/80 border-t border-zinc-800/80 p-3 flex justify-end gap-3">
        {metadata.actions.map((act, idx) => (
          <button
            key={idx}
            onClick={() => onActionClick(act.action)}
            className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors flex items-center gap-2 ${
              idx === metadata.actions.length - 1 
                ? 'bg-purple-600 hover:bg-purple-500 text-white shadow-lg shadow-purple-500/20'
                : 'bg-zinc-800 hover:bg-zinc-700 text-zinc-200'
            }`}
          >
            {act.label}
            {act.action === 'navigate_crm' || act.action === 'navigate_outreach' ? (
              <ExternalLink className="w-4 h-4" />
            ) : null}
          </button>
        ))}
      </div>
    </div>
  );
};
