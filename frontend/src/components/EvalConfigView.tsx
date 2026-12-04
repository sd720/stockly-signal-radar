import React from 'react';
import { BarChart3, Sliders, AlertCircle } from 'lucide-react';
import type { EvalSummary, SignalDefinition } from '../types';

interface EvalConfigViewProps {
  evaluation: EvalSummary | null;
  signals: SignalDefinition[];
}

export const EvalConfigView: React.FC<EvalConfigViewProps> = ({
  evaluation,
  signals,
}) => {
  return (
    <div className="space-y-6">
      {/* Evaluation Benchmark */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-blue-600" />
            <h2 className="text-base font-bold text-slate-900">
              Hand-Labeled Evaluation Benchmark
            </h2>
          </div>
          {evaluation?.available && (
            <span className="font-mono-num text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded-md">
              {evaluation.total_documents} docs ({evaluation.positive_documents} pos /{' '}
              {evaluation.negative_documents} neg · {((evaluation.negative_pass_rate || 0) * 100).toFixed(0)}% neg clean)
            </span>
          )}
        </div>

        {!evaluation?.available ? (
          <p className="text-sm text-slate-500">
            Evaluation report not found. Run <code>python scripts/evaluate.py</code>.
          </p>
        ) : (
          <>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {[
                { label: 'Direct Matches', data: evaluation.direct_metrics },
                { label: 'Indirect Matches', data: evaluation.indirect_metrics },
                { label: 'Overall Pipeline', data: evaluation.overall_metrics },
              ].map((block) => (
                <div
                  key={block.label}
                  className="border border-slate-200 rounded-lg p-3.5 bg-slate-50/50 space-y-2"
                >
                  <div className="text-xs font-semibold uppercase text-slate-600">
                    {block.label}
                  </div>
                  <div className="grid grid-cols-3 gap-2 font-mono-num">
                    <div>
                      <div className="text-[11px] text-slate-500">Precision</div>
                      <div className="text-lg font-bold text-slate-900">
                        {((block.data?.precision || 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] text-slate-500">Recall</div>
                      <div className="text-lg font-bold text-slate-900">
                        {((block.data?.recall || 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] text-slate-500">F1</div>
                      <div className="text-lg font-bold text-blue-700">
                        {((block.data?.f1 || 0) * 100).toFixed(1)}%
                      </div>
                    </div>
                  </div>
                  <div className="font-mono-num text-[11px] text-slate-500">
                    TP {block.data?.tp} · FP {block.data?.fp} · FN {block.data?.fn}
                  </div>
                </div>
              ))}
            </div>

            {evaluation.failure_cases && evaluation.failure_cases.length > 0 && (
              <div className="space-y-2.5 pt-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-700">
                  <AlertCircle className="w-4 h-4 text-amber-600" />
                  Observed Failure Cases ({evaluation.failure_cases.length})
                </div>
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                  {evaluation.failure_cases.map((fc) => (
                    <div
                      key={fc.doc_id}
                      className="border border-slate-200 rounded-lg p-3.5 text-xs space-y-1.5 bg-white"
                    >
                      <div className="flex items-center justify-between font-semibold text-slate-900">
                        <span>
                          {fc.doc_id} · {fc.company}
                        </span>
                        <span className="font-mono-num text-[11px] text-amber-700">
                          FP: {fc.false_positives.length} · FN: {fc.false_negatives.length}
                        </span>
                      </div>
                      <p className="text-slate-600 italic">&ldquo;{fc.text_excerpt}&rdquo;</p>
                      {fc.false_positives.length > 0 && (
                        <div className="font-mono-num text-red-700">
                          False Positives: {fc.false_positives.map((x) => `${x[0]} (${x[1]})`).join(', ')}
                        </div>
                      )}
                      {fc.false_negatives.length > 0 && (
                        <div className="font-mono-num text-amber-800">
                          False Negatives: {fc.false_negatives.map((x) => `${x[0]} (${x[1]})`).join(', ')}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Signal Catalog from config/signals.yaml */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 bg-slate-50/70 flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-700">
            <Sliders className="w-4 h-4 text-slate-500" />
            Configured Signals (config/signals.yaml · {signals.length} signals)
          </div>
          <span className="text-xs text-slate-500">Editable without code changes</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500 bg-slate-50/40">
                <th className="py-2.5 px-4">Signal</th>
                <th className="py-2.5 px-4">Strength</th>
                <th className="py-2.5 px-4 text-right">Weight</th>
                <th className="py-2.5 px-4">Stockly Modules</th>
                <th className="py-2.5 px-4">Buyer Personas</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {signals.map((s) => (
                <tr key={s.id}>
                  <td className="py-2.5 px-4">
                    <div className="font-semibold text-slate-900">{s.name}</div>
                    <div className="font-mono-num text-[11px] text-slate-400">{s.id}</div>
                  </td>
                  <td className="py-2.5 px-4 font-medium text-slate-700">{s.strength}</td>
                  <td className="py-2.5 px-4 text-right font-mono-num font-semibold">
                    {s.weight.toFixed(1)}
                  </td>
                  <td className="py-2.5 px-4">
                    <div className="flex flex-wrap gap-1">
                      {s.stockly_modules.map((m) => (
                        <span
                          key={m}
                          className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 text-[11px]"
                        >
                          {m}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="py-2.5 px-4 text-slate-600">{s.buyer_personas.join(', ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
