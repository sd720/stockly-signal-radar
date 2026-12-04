export interface SignalMatch {
  company: string;
  domain?: string | null;
  signal_id: string;
  signal_name: string;
  strength: 'Very high' | 'High' | 'Medium-high' | 'Conditional' | 'Low';
  match_type: 'direct' | 'indirect';
  evidence_quote: string;
  source_type: 'job_posting' | 'sec_filing' | 'news';
  source_name: string;
  source_url: string;
  published_at?: string | null;
  confidence: number;
  reason: string;
  stockly_alignment: string[];
  doc_id: string;
  doc_title: string;
  is_new_since_last_run?: boolean;
}

export interface ScoreBreakdown {
  base_signal_score: number;
  breadth_bonus: number;
  source_diversity_bonus: number;
  cross_source_confirmation_bonus: number;
  raw_total: number;
  final_score: number;
  tier_cap_applied?: string | null;
  formula_summary: string;
  per_signal_contributions: Array<{
    signal_id: string;
    signal_name: string;
    strength: string;
    match_type: string;
    weight: number;
    confidence: number;
    recency: number;
    recency_note: string;
    repeat_factor: number;
    contribution: number;
  }>;
}

export interface CompanyRecord {
  rank: number;
  canonical_key: string;
  company: string;
  aliases: string[];
  domain?: string | null;
  location?: string | null;
  industry_naics?: string | null;
  sic_code?: string | null;
  employee_estimate?: number | null;
  icp_status: 'matched' | 'unverified_size' | 'filtered_out';
  icp_reason: string;
  score: number;
  tier: 'Hot' | 'Warm' | 'Watch';
  signal_count: number;
  distinct_signal_count: number;
  top_signals: string[];
  matched_stockly_modules: string[];
  source_types: string[];
  date_last_seen?: string | null;
  buyer_persona: string;
  outreach_angle: string;
  score_breakdown?: ScoreBreakdown | null;
  signals: SignalMatch[];
}

export interface SourceRunStats {
  source_name: string;
  documents_fetched: number;
  documents_cached: number;
  documents_live: number;
  errors: string[];
  retries: number;
  duration_ms: number;
}

export interface RunLog {
  run_id: string;
  mode: string;
  query?: string | null;
  region?: string | null;
  started_at: string;
  finished_at?: string | null;
  status: string;
  sources_hit: string[];
  source_stats: SourceRunStats[];
  documents_fetched: number;
  documents_new: number;
  documents_icp_kept: number;
  documents_icp_dropped: number;
  staffing_dropped: number;
  staffing_resolved: number;
  matches_total: number;
  matches_direct: number;
  matches_indirect: number;
  rejected_ungrounded_quotes: number;
  companies_ranked: number;
  llm_provider: string;
  llm_input_tokens: number;
  llm_output_tokens: number;
  llm_cost_usd: number;
  estimated_cost_per_100_docs_usd: number;
  errors: string[];
}

export interface ScanResult {
  run_log: RunLog | null;
  companies: CompanyRecord[];
  filtered_out_companies: Array<{
    company: string;
    domain?: string | null;
    reason: string;
    docs_count: number;
  }>;
}

export interface SignalDefinition {
  id: string;
  name: string;
  strength: string;
  weight: number;
  stockly_modules: string[];
  buyer_personas: string[];
  description: string;
  direct_patterns: string[];
  indirect_cues: string[];
}

export interface EvalSummary {
  available: boolean;
  total_documents?: number;
  positive_documents?: number;
  negative_documents?: number;
  negative_pass_rate?: number;
  direct_metrics?: { tp: number; fp: number; fn: number; precision: number; recall: number; f1: number };
  indirect_metrics?: { tp: number; fp: number; fn: number; precision: number; recall: number; f1: number };
  overall_metrics?: { tp: number; fp: number; fn: number; precision: number; recall: number; f1: number };
  failure_cases?: Array<{
    doc_id: string;
    company: string;
    title: string;
    text_excerpt: string;
    expected: Array<{ signal_id: string; match_type: string }>;
    predicted: Array<{ signal_id: string; match_type: string; quote: string; confidence: number }>;
    false_positives: Array<[string, string]>;
    false_negatives: Array<[string, string]>;
    note?: string;
  }>;
}
