import React, { useState } from 'react';
import { Play, Search, RefreshCw, Download } from 'lucide-react';

interface RunPanelProps {
  loading: boolean;
  onStartScan: (params: {
    mode: 'on_demand' | 'scheduled_incremental';
    query: string;
    region: string;
    sources: string[];
    useCache: boolean;
    useLlm: boolean;
  }) => void;
  onLookupDomain: (domainOrName: string) => void;
  hasResults: boolean;
}

const ALL_SOURCES = [
  { id: 'greenhouse', label: 'Greenhouse' },
  { id: 'ashby', label: 'Ashby' },
  { id: 'lever', label: 'Lever' },
  { id: 'sec_edgar', label: 'SEC EDGAR (10-K/10-Q)' },
  { id: 'trade_news', label: 'Trade News RSS' },
];

export const RunPanel: React.FC<RunPanelProps> = ({
  loading,
  onStartScan,
  onLookupDomain,
  hasResults,
}) => {
  const [mode, setMode] = useState<'on_demand' | 'scheduled_incremental'>('on_demand');
  const [query, setQuery] = useState('');
  const [region, setRegion] = useState('US');
  const [sources, setSources] = useState<string[]>(ALL_SOURCES.map((s) => s.id));
  const [useCache, setUseCache] = useState(true);
  const [useLlm, setUseLlm] = useState(true);
  const [lookupInput, setLookupInput] = useState('');

  const toggleSource = (id: string) => {
    setSources((prev) =>
      prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]
    );
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3">
      <div className="flex flex-col lg:flex-row lg:items-center gap-3 justify-between">
        <div className="flex flex-wrap items-center gap-2 flex-1">
          <div className="flex items-center bg-slate-100 rounded-lg p-0.5 border border-slate-200">
            <button
              type="button"
              onClick={() => setMode('on_demand')}
              className={`px-2.5 py-1 text-xs font-medium rounded-md transition ${
                mode === 'on_demand'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              On-Demand Scan
            </button>
            <button
              type="button"
              onClick={() => setMode('scheduled_incremental')}
              className={`px-2.5 py-1 text-xs font-medium rounded-md transition ${
                mode === 'scheduled_incremental'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Incremental Refresh
            </button>
          </div>

          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Optional focus query (e.g. kanban, safety stock, shortage)..."
            className="flex-1 min-w-[220px] px-3 py-1.5 text-sm bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500"
          />

          <select
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            className="px-2.5 py-1.5 text-sm bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500/30"
          >
            <option value="US">US ICP (NAICS 31-33)</option>
            <option value="ALL">Global (All Regions)</option>
          </select>

          <button
            type="button"
            disabled={loading || sources.length === 0}
            onClick={() =>
              onStartScan({ mode, query, region, sources, useCache, useLlm })
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 rounded-lg transition cursor-pointer"
          >
            {loading ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4" />
            )}
            {loading ? 'Scanning...' : 'Run Radar'}
          </button>
        </div>

        <div className="flex items-center gap-2 border-t lg:border-t-0 lg:border-l border-slate-200 pt-2 lg:pt-0 lg:pl-3">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={lookupInput}
              onChange={(e) => setLookupInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && lookupInput.trim() && !loading) {
                  onLookupDomain(lookupInput.trim());
                }
              }}
              placeholder="Lookup domain (e.g. formlabs.com)"
              className="pl-8 pr-3 py-1.5 text-sm bg-slate-50 border border-slate-200 rounded-lg w-56 focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500"
            />
          </div>
          <button
            type="button"
            disabled={loading || !lookupInput.trim()}
            onClick={() => onLookupDomain(lookupInput.trim())}
            className="px-3 py-1.5 text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 disabled:opacity-50 rounded-lg transition cursor-pointer"
          >
            Lookup
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t border-slate-100 text-xs text-slate-600">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-medium text-slate-500">Sources:</span>
          {ALL_SOURCES.map((src) => (
            <label key={src.id} className="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={sources.includes(src.id)}
                onChange={() => toggleSource(src.id)}
                className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
              />
              <span>{src.label}</span>
            </label>
          ))}
          <span className="text-slate-300">|</span>
          <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
              className="rounded border-slate-300 text-blue-600"
            />
            <span>Use Raw Cache</span>
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={useLlm}
              onChange={(e) => setUseLlm(e.target.checked)}
              className="rounded border-slate-300 text-blue-600"
            />
            <span>Hybrid LLM Classifier</span>
          </label>
        </div>

        {hasResults && (
          <div className="flex items-center gap-2">
            <a
              href="/api/export/companies.csv"
              className="inline-flex items-center gap-1 px-2.5 py-1 font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md transition"
            >
              <Download className="w-3.5 h-3.5" />
              Companies CSV
            </a>
            <a
              href="/api/export/signals.csv"
              className="inline-flex items-center gap-1 px-2.5 py-1 font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md transition"
            >
              <Download className="w-3.5 h-3.5" />
              Signals CSV
            </a>
            <a
              href="/api/export/json"
              className="inline-flex items-center gap-1 px-2.5 py-1 font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-md transition"
            >
              <Download className="w-3.5 h-3.5" />
              JSON
            </a>
          </div>
        )}
      </div>
    </div>
  );
};
