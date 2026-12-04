import React, { useState } from 'react';
import {
  X,
  Copy,
  Check,
  ExternalLink,
  ShieldCheck,
  UserCheck,
  Calculator,
} from 'lucide-react';
import type { CompanyRecord } from '../types';

interface CompanyDrilldownProps {
  company: CompanyRecord;
  onClose: () => void;
}

const STRENGTH_BADGE: Record<string, string> = {
  'Very high': 'bg-red-50 text-red-700 border-red-200',
  High: 'bg-orange-50 text-orange-700 border-orange-200',
  'Medium-high': 'bg-amber-50 text-amber-700 border-amber-200',
  Conditional: 'bg-sky-50 text-sky-700 border-sky-200',
  Low: 'bg-slate-100 text-slate-600 border-slate-200',
};

export const CompanyDrilldown: React.FC<CompanyDrilldownProps> = ({
  company,
  onClose,
}) => {
  const [copied, setCopied] = useState(false);

  const copyAngle = () => {
    navigator.clipboard.writeText(company.outreach_angle);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm flex flex-col h-full max-h-[calc(100vh-12rem)] overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-200 flex items-start justify-between gap-3 bg-slate-50/60">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono-num text-xs font-semibold text-slate-500">
              #{company.rank}
            </span>
            <h2 className="text-lg font-bold text-slate-900">{company.company}</h2>
            <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-slate-900 text-white">
              {company.tier} · {company.score.toFixed(2)}
            </span>
          </div>
          <div className="text-xs text-slate-500 mt-1 flex flex-wrap items-center gap-2.5">
            {company.domain && (
              <a
                href={`https://${company.domain}`}
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline inline-flex items-center gap-0.5"
              >
                {company.domain}
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
            <span>{company.location || 'United States'}</span>
            {company.industry_naics && <span>NAICS {company.industry_naics}</span>}
            {company.sic_code && <span>SIC {company.sic_code}</span>}
            {company.employee_estimate && (
              <span>~{company.employee_estimate.toLocaleString()} employees</span>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 rounded-lg transition cursor-pointer"
          aria-label="Close drill-down"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="p-5 overflow-y-auto space-y-5">
        {/* Sales Hand-off */}
        <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-4 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-blue-900 uppercase tracking-wide">
              <UserCheck className="w-4 h-4 text-blue-600" />
              Sales Hand-off · Target Buyer: {company.buyer_persona}
            </div>
            <button
              type="button"
              onClick={copyAngle}
              className="inline-flex items-center gap-1 text-xs font-medium px-2 py-1 rounded bg-white border border-blue-200 text-blue-700 hover:bg-blue-50 cursor-pointer"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copied' : 'Copy Angle'}
            </button>
          </div>
          <p className="text-sm text-slate-800 leading-relaxed">{company.outreach_angle}</p>
        </div>

        {/* Explainable Score Calculation */}
        {company.score_breakdown && (
          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-4 space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 uppercase tracking-wide">
              <Calculator className="w-4 h-4 text-slate-500" />
              Explainable Score Breakdown
            </div>
            <p className="font-mono-num text-xs text-slate-700 bg-white border border-slate-200 rounded px-3 py-2">
              {company.score_breakdown.formula_summary}
            </p>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="bg-white border border-slate-200 rounded px-2.5 py-1.5">
                <div className="text-slate-500">Base Signal</div>
                <div className="font-mono-num font-semibold text-slate-900">
                  {company.score_breakdown.base_signal_score}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded px-2.5 py-1.5">
                <div className="text-slate-500">Breadth Bonus</div>
                <div className="font-mono-num font-semibold text-slate-900">
                  +{company.score_breakdown.breadth_bonus}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded px-2.5 py-1.5">
                <div className="text-slate-500">Source Diversity</div>
                <div className="font-mono-num font-semibold text-slate-900">
                  +{company.score_breakdown.source_diversity_bonus}
                </div>
              </div>
              <div className="bg-white border border-slate-200 rounded px-2.5 py-1.5">
                <div className="text-slate-500">Cross-Source Confirm</div>
                <div className="font-mono-num font-semibold text-slate-900">
                  +{company.score_breakdown.cross_source_confirmation_bonus}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Grounded Evidence Rows */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wide">
              Verified Buying Signals ({company.signals.length})
            </h3>
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
              <ShieldCheck className="w-3.5 h-3.5" />
              100% Verbatim Quote Grounded
            </span>
          </div>

          <div className="space-y-2.5">
            {company.signals.map((s, idx) => (
              <div
                key={`${s.signal_id}-${idx}`}
                className="border border-slate-200 rounded-lg p-3.5 space-y-2 hover:border-slate-300 transition"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-sm text-slate-900">
                      {s.signal_name}
                    </span>
                    <span
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded border ${
                        STRENGTH_BADGE[s.strength] || STRENGTH_BADGE.Low
                      }`}
                    >
                      {s.strength}
                    </span>
                    <span
                      className={`text-[11px] font-medium px-2 py-0.5 rounded ${
                        s.match_type === 'direct'
                          ? 'bg-emerald-50 text-emerald-700'
                          : 'bg-indigo-50 text-indigo-700'
                      }`}
                    >
                      {s.match_type === 'direct' ? 'Direct' : 'Indirect'}
                    </span>
                  </div>
                  <div className="font-mono-num text-xs text-slate-500">
                    conf {s.confidence.toFixed(2)} · {s.published_at || 'Recent'}
                  </div>
                </div>

                <blockquote className="text-xs text-slate-800 bg-slate-50 border border-slate-200 rounded px-3 py-2 font-mono-num leading-relaxed">
                  &ldquo;{s.evidence_quote}&rdquo;
                </blockquote>

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                  <span>{s.reason}</span>
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                      {s.source_type.replace('_', ' ')} ({s.source_name})
                    </span>
                    <a
                      href={s.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline"
                    >
                      Source
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1 pt-0.5">
                  {s.stockly_alignment.map((mod) => (
                    <span
                      key={mod}
                      className="text-[11px] px-2 py-0.5 rounded bg-blue-50 text-blue-700 font-medium"
                    >
                      Stockly: {mod}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
