import React from 'react';
import { Activity, AlertTriangle, CheckCircle2, Cpu, Database } from 'lucide-react';
import type { RunLog } from '../types';

interface RunLogViewProps {
  runLog: RunLog | null;
  filteredOut: Array<{
    company: string;
    domain?: string | null;
    reason: string;
    docs_count: number;
  }>;
}

export const RunLogView: React.FC<RunLogViewProps> = ({ runLog, filteredOut }) => {
  if (!runLog) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-500">
        No scan run log available yet.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Pipeline Telemetry */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">Docs Fetched</div>
          <div className="font-mono-num text-xl font-bold text-slate-900 mt-1">
            {runLog.documents_fetched}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            {runLog.documents_new} new docs
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">ICP Kept / Drop</div>
          <div className="font-mono-num text-xl font-bold text-slate-900 mt-1">
            {runLog.documents_icp_kept} / {runLog.documents_icp_dropped}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            Staffing: {runLog.staffing_dropped} drop, {runLog.staffing_resolved} res
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">Signals Found</div>
          <div className="font-mono-num text-xl font-bold text-slate-900 mt-1">
            {runLog.matches_total}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            {runLog.matches_direct} direct · {runLog.matches_indirect} indirect
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">Ungrounded Rejected</div>
          <div className="font-mono-num text-xl font-bold text-emerald-700 mt-1">
            {runLog.rejected_ungrounded_quotes}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">Strict quote gate</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">LLM Tokens</div>
          <div className="font-mono-num text-xl font-bold text-slate-900 mt-1">
            {(runLog.llm_input_tokens + runLog.llm_output_tokens).toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            Provider: {runLog.llm_provider}
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-3.5">
          <div className="text-[11px] font-medium text-slate-500 uppercase">Run Cost (USD)</div>
          <div className="font-mono-num text-xl font-bold text-slate-900 mt-1">
            ${runLog.llm_cost_usd.toFixed(4)}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            Est ${runLog.estimated_cost_per_100_docs_usd.toFixed(3)} / 100 docs
          </div>
        </div>
      </div>

      {/* Source Breakdown */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <Database className="w-4 h-4 text-slate-500" />
            Source Connectors ({runLog.run_id})
          </div>
          <div className="font-mono-num text-xs text-slate-500">
            Mode: {runLog.mode} · Status: {runLog.status}
          </div>
        </div>
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500 bg-slate-50/40">
              <th className="py-2.5 px-4">Connector</th>
              <th className="py-2.5 px-4 text-right">Fetched</th>
              <th className="py-2.5 px-4 text-right">Cached</th>
              <th className="py-2.5 px-4 text-right">Live</th>
              <th className="py-2.5 px-4 text-right">Retries</th>
              <th className="py-2.5 px-4 text-right">Duration</th>
              <th className="py-2.5 px-4">Status / Errors</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {runLog.source_stats.map((st) => (
              <tr key={st.source_name}>
                <td className="py-2.5 px-4 font-semibold text-slate-900">{st.source_name}</td>
                <td className="py-2.5 px-4 text-right font-mono-num">{st.documents_fetched}</td>
                <td className="py-2.5 px-4 text-right font-mono-num text-slate-600">
                  {st.documents_cached}
                </td>
                <td className="py-2.5 px-4 text-right font-mono-num text-blue-600">
                  {st.documents_live}
                </td>
                <td className="py-2.5 px-4 text-right font-mono-num">{st.retries}</td>
                <td className="py-2.5 px-4 text-right font-mono-num text-slate-600">
                  {(st.duration_ms / 1000).toFixed(2)}s
                </td>
                <td className="py-2.5 px-4 text-xs">
                  {st.errors.length === 0 ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Clean
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-amber-700">
                      <AlertTriangle className="w-3.5 h-3.5" /> {st.errors.length} warning(s)
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Errors if any */}
      {runLog.errors.length > 0 && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900 uppercase">
            <Activity className="w-4 h-4" />
            Connector Warnings / Errors ({runLog.errors.length})
          </div>
          <ul className="text-xs text-amber-900 font-mono-num space-y-1 max-h-40 overflow-y-auto">
            {runLog.errors.map((err, i) => (
              <li key={i}>• {err}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Filtered Out Companies */}
      {filteredOut.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50/70 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <Cpu className="w-4 h-4 text-slate-500" />
            ICP Filtered-Out Entities ({filteredOut.length})
          </div>
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500">
                <th className="py-2 px-4">Company</th>
                <th className="py-2 px-4">Docs</th>
                <th className="py-2 px-4">Filter Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredOut.map((f, i) => (
                <tr key={i}>
                  <td className="py-2 px-4 font-medium text-slate-800">{f.company}</td>
                  <td className="py-2 px-4 font-mono-num text-slate-500">{f.docs_count}</td>
                  <td className="py-2 px-4 text-slate-600">{f.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
