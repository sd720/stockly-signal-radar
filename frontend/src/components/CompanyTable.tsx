import React from 'react';
import { ExternalLink, ChevronRight } from 'lucide-react';
import type { CompanyRecord } from '../types';

interface CompanyTableProps {
  companies: CompanyRecord[];
  selectedKey: string | null;
  compact?: boolean;
  onSelect: (company: CompanyRecord) => void;
}

const TIER_STYLES: Record<string, string> = {
  Hot: 'bg-orange-50 text-orange-700 border-orange-200',
  Warm: 'bg-amber-50 text-amber-700 border-amber-200',
  Watch: 'bg-slate-100 text-slate-700 border-slate-200',
};

const SOURCE_LABELS: Record<string, string> = {
  job_posting: 'Jobs',
  sec_filing: 'SEC 10-K/Q',
  news: 'News',
};

export const CompanyTable: React.FC<CompanyTableProps> = ({
  companies,
  selectedKey,
  compact = false,
  onSelect,
}) => {
  if (companies.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-10 text-center">
        <p className="text-sm font-medium text-slate-800">No matching companies for the current filters.</p>
        <p className="text-xs text-slate-500 mt-1">
          Clear tier/signal filters or click Run Radar above to scan public ATS boards, SEC EDGAR filings, and manufacturing news.
        </p>
      </div>
    );
  }

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="py-2.5 px-3 w-12">Rank</th>
              <th className="py-2.5 px-3">Company &amp; ICP</th>
              <th className="py-2.5 px-3 w-24">Tier</th>
              <th className="py-2.5 px-3 w-24 text-right">Score</th>
              <th className="py-2.5 px-3">Top Buying Signals</th>
              {!compact && <th className="py-2.5 px-3">Stockly Alignment</th>}
              {!compact && <th className="py-2.5 px-3 w-28">Last Seen</th>}
              <th className="py-2.5 px-3 w-8"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-sm">
            {companies.map((c) => {
              const isSelected = c.canonical_key === selectedKey;
              return (
                <tr
                  key={c.canonical_key}
                  onClick={() => onSelect(c)}
                  className={`cursor-pointer transition-colors ${
                    isSelected
                      ? 'bg-blue-50/70 hover:bg-blue-50'
                      : 'hover:bg-slate-50/90'
                  }`}
                >
                  <td className="py-3 px-3 font-mono-num text-xs font-semibold text-slate-500">
                    #{c.rank}
                  </td>
                  <td className="py-3 px-3">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-slate-900">{c.company}</span>
                      {c.domain && (
                        <a
                          href={`https://${c.domain}`}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="inline-flex items-center gap-0.5 text-xs text-blue-600 hover:underline"
                        >
                          {c.domain}
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5 flex flex-wrap items-center gap-2">
                      <span>{c.location || 'United States'}</span>
                      {c.industry_naics && (
                        <span className="font-mono-num text-[11px] bg-slate-100 px-1.5 py-0.2 rounded">
                          NAICS {c.industry_naics}
                        </span>
                      )}
                      {c.employee_estimate && (
                        <span className="font-mono-num text-[11px] text-slate-500">
                          ~{c.employee_estimate.toLocaleString()} emp
                        </span>
                      )}
                      <span className="text-[11px] text-slate-400">
                        {c.source_types.map((s) => SOURCE_LABELS[s] || s).join(' + ')}
                      </span>
                    </div>
                  </td>
                  <td className="py-3 px-3">
                    <span
                      className={`inline-flex items-center px-2 py-0.5 text-xs font-semibold rounded-md border ${
                        TIER_STYLES[c.tier] || TIER_STYLES.Watch
                      }`}
                    >
                      {c.tier}
                    </span>
                  </td>
                  <td className="py-3 px-3 text-right font-mono-num font-semibold text-slate-900">
                    {c.score.toFixed(2)}
                    <div className="text-[11px] font-normal text-slate-500">
                      {c.distinct_signal_count} sigs ({c.signal_count})
                    </div>
                  </td>
                  <td className="py-3 px-3 max-w-xs">
                    <div className="flex flex-wrap gap-1">
                      {c.top_signals.slice(0, 3).map((sig) => (
                        <span
                          key={sig}
                          className="inline-block text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-700 truncate max-w-[230px]"
                          title={sig}
                        >
                          {sig}
                        </span>
                      ))}
                    </div>
                  </td>
                  {!compact && (
                    <td className="py-3 px-3">
                      <div className="flex flex-wrap gap-1">
                        {c.matched_stockly_modules.slice(0, 3).map((mod) => (
                          <span
                            key={mod}
                            className="inline-block text-[11px] font-medium px-2 py-0.5 rounded bg-blue-50 text-blue-700"
                          >
                            {mod}
                          </span>
                        ))}
                      </div>
                    </td>
                  )}
                  {!compact && (
                    <td className="py-3 px-3 font-mono-num text-xs text-slate-500">
                      {c.date_last_seen || '—'}
                    </td>
                  )}
                  <td className="py-3 px-2 text-slate-400">
                    <ChevronRight className="w-4 h-4" />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
