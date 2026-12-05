import { useEffect, useMemo, useState } from 'react';
import { Radar, Building2, ScrollText, FlaskConical } from 'lucide-react';
import type { CompanyRecord, EvalSummary, ScanResult, SignalDefinition } from './types';
import { RunPanel } from './components/RunPanel';
import { CompanyTable } from './components/CompanyTable';
import { CompanyDrilldown } from './components/CompanyDrilldown';
import { RunLogView } from './components/RunLogView';
import { EvalConfigView } from './components/EvalConfigView';

type Tab = 'radar' | 'runlog' | 'eval';

export function App() {
  const [tab, setTab] = useState<Tab>('radar');
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [signals, setSignals] = useState<SignalDefinition[]>([]);
  const [evaluation, setEvaluation] = useState<EvalSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [selectedCompany, setSelectedCompany] = useState<CompanyRecord | null>(null);
  const [tierFilter, setTierFilter] = useState<string>('All');
  const [signalFilter, setSignalFilter] = useState<string>('All');
  const [sourceFilter, setSourceFilter] = useState<string>('All');
  const [searchText, setSearchText] = useState<string>('');

  const loadInitial = async () => {
    try {
      const [latestRes, sigRes, evalRes] = await Promise.all([
        fetch('/api/runs/latest'),
        fetch('/api/config/signals'),
        fetch('/api/evaluation'),
      ]);
      if (latestRes.ok) {
        const latestData: ScanResult = await latestRes.json();
        setScan(latestData);
        if (latestData.companies.length > 0) {
          setSelectedCompany(latestData.companies[0]);
        }
      }
      if (sigRes.ok) {
        const sigData = await sigRes.json();
        setSignals(sigData.signals || []);
      }
      if (evalRes.ok) {
        setEvaluation(await evalRes.json());
      }
    } catch (err) {
      setErrorMsg(String(err));
    }
  };

  useEffect(() => {
    loadInitial();
  }, []);

  const handleStartScan = async (params: {
    mode: 'on_demand' | 'scheduled_incremental';
    query: string;
    region: string;
    sources: string[];
    useCache: boolean;
    useLlm: boolean;
  }) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch('/api/scans', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode: params.mode,
          query: params.query.trim() || null,
          region: params.region,
          sources: params.sources,
          use_cache: params.useCache,
          use_llm: params.useLlm,
          max_docs_per_source: 250,
          only_new: params.mode === 'scheduled_incremental',
        }),
      });
      if (!res.ok) throw new Error(`Scan failed (${res.status})`);
      const data: ScanResult = await res.json();
      setScan(data);
      setSelectedCompany(data.companies[0] || null);
      setTab('radar');
    } catch (err) {
      setErrorMsg(String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleLookupDomain = async (domainOrName: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/lookup?domain_or_name=${encodeURIComponent(domainOrName)}`,
        { method: 'POST' }
      );
      if (!res.ok) throw new Error(`Lookup failed (${res.status})`);
      const data: ScanResult = await res.json();
      setScan(data);
      setSelectedCompany(data.companies[0] || null);
      setTab('radar');
    } catch (err) {
      setErrorMsg(String(err));
    } finally {
      setLoading(false);
    }
  };

  const filteredCompanies = useMemo(() => {
    const list = scan?.companies || [];
    return list.filter((c) => {
      if (tierFilter !== 'All' && c.tier !== tierFilter) return false;
      if (signalFilter !== 'All' && !c.signals.some((s) => s.signal_id === signalFilter))
        return false;
      if (sourceFilter !== 'All' && !c.source_types.includes(sourceFilter)) return false;
      if (searchText.trim()) {
        const q = searchText.toLowerCase();
        const hit =
          c.company.toLowerCase().includes(q) ||
          (c.domain || '').toLowerCase().includes(q) ||
          (c.location || '').toLowerCase().includes(q) ||
          c.signals.some((s) => s.evidence_quote.toLowerCase().includes(q));
        if (!hit) return false;
      }
      return true;
    });
  }, [scan, tierFilter, signalFilter, sourceFilter, searchText]);

  const tierCounts = useMemo(() => {
    const all = scan?.companies || [];
    return {
      All: all.length,
      Hot: all.filter((c) => c.tier === 'Hot').length,
      Warm: all.filter((c) => c.tier === 'Warm').length,
      Watch: all.filter((c) => c.tier === 'Watch').length,
    };
  }, [scan]);

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {/* Top Bar */}
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-slate-900 text-white flex items-center justify-center">
              <Radar className="w-4 h-4 text-orange-400" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-sm tracking-tight text-slate-900">
                  Stockly Signal Radar
                </span>
                <span className="text-[11px] font-medium px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                  Analytos Labs GTM
                </span>
              </div>
              <p className="text-[11px] text-slate-500 hidden sm:block">
                Evidence-grounded manufacturing buying signals on top of ERP
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg border border-slate-200">
            <button
              type="button"
              onClick={() => setTab('radar')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition cursor-pointer ${
                tab === 'radar'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Building2 className="w-3.5 h-3.5" />
              Ranked Companies ({scan?.companies.length || 0})
            </button>
            <button
              type="button"
              onClick={() => setTab('runlog')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition cursor-pointer ${
                tab === 'runlog'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <ScrollText className="w-3.5 h-3.5" />
              Run Log &amp; Cost
            </button>
            <button
              type="button"
              onClick={() => setTab('eval')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition cursor-pointer ${
                tab === 'eval'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <FlaskConical className="w-3.5 h-3.5" />
              Eval &amp; Signals
            </button>
          </nav>
        </div>
      </header>

      <main className="max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-5 space-y-4 flex-1">
        <RunPanel
          loading={loading}
          onStartScan={handleStartScan}
          onLookupDomain={handleLookupDomain}
          hasResults={(scan?.companies.length || 0) > 0}
        />

        {errorMsg && (
          <div className="bg-red-50 border border-red-200 text-red-800 text-xs rounded-lg px-4 py-2.5">
            {errorMsg}
          </div>
        )}

        {tab === 'radar' && (
          <>
            {/* Filter Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-slate-200 rounded-xl px-4 py-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                {(['All', 'Hot', 'Warm', 'Watch'] as const).map((tier) => (
                  <button
                    key={tier}
                    type="button"
                    onClick={() => setTierFilter(tier)}
                    className={`px-2.5 py-1 text-xs font-medium rounded-md transition cursor-pointer ${
                      tierFilter === tier
                        ? 'bg-slate-900 text-white'
                        : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    {tier} ({tierCounts[tier]})
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={signalFilter}
                  onChange={(e) => setSignalFilter(e.target.value)}
                  className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg max-w-[230px]"
                >
                  <option value="All">All Buying Signals (15)</option>
                  {signals.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.strength})
                    </option>
                  ))}
                </select>

                <select
                  value={sourceFilter}
                  onChange={(e) => setSourceFilter(e.target.value)}
                  className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg"
                >
                  <option value="All">All Source Types</option>
                  <option value="job_posting">Job Postings</option>
                  <option value="sec_filing">SEC Filings (10-K/10-Q)</option>
                  <option value="news">Trade News</option>
                </select>

                <input
                  type="text"
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="Filter company or quote..."
                  className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg w-48"
                />
              </div>
            </div>

            {/* Split Workbench: Table + Drilldown */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
              <div className={selectedCompany ? 'xl:col-span-7' : 'xl:col-span-12'}>
                <CompanyTable
                  companies={filteredCompanies}
                  selectedKey={selectedCompany?.canonical_key || null}
                  compact={Boolean(selectedCompany)}
                  onSelect={(c) => setSelectedCompany(c)}
                />
              </div>
              {selectedCompany && (
                <div className="xl:col-span-5 xl:sticky xl:top-20">
                  <CompanyDrilldown
                    company={selectedCompany}
                    onClose={() => setSelectedCompany(null)}
                  />
                </div>
              )}
            </div>
          </>
        )}

        {tab === 'runlog' && (
          <RunLogView
            runLog={scan?.run_log || null}
            filteredOut={scan?.filtered_out_companies || []}
          />
        )}

        {tab === 'eval' && (
          <EvalConfigView evaluation={evaluation} signals={signals} />
        )}
      </main>
    </div>
  );
}

export default App;
