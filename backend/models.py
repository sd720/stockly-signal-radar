from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


SourceType = Literal["job_posting", "sec_filing", "news"]
MatchType = Literal["direct", "indirect"]
StrengthType = Literal["Very high", "High", "Medium-high", "Conditional", "Low"]
TierType = Literal["Hot", "Warm", "Watch"]


class SignalDefinition(BaseModel):
    id: str
    name: str
    strength: StrengthType
    weight: float
    stockly_modules: list[str] = Field(default_factory=list)
    buyer_personas: list[str] = Field(default_factory=list)
    description: str
    direct_patterns: list[str] = Field(default_factory=list)
    indirect_cues: list[str] = Field(default_factory=list)
    outreach_angle: str = ""


class RawDocument(BaseModel):
    doc_id: str
    source_name: str               # e.g. "greenhouse", "ashby", "lever", "sec_edgar", "google_news"
    source_type: SourceType        # "job_posting" | "sec_filing" | "news"
    source_url: str
    company_raw: str
    domain_hint: Optional[str] = None
    location_raw: Optional[str] = None
    title: str
    text: str
    published_at: Optional[str] = None  # YYYY-MM-DD
    fetched_at: str
    from_cache: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class SignalMatch(BaseModel):
    company: str
    domain: Optional[str] = None
    signal_id: str
    signal_name: str
    strength: StrengthType
    match_type: MatchType
    evidence_quote: str
    source_type: SourceType
    source_name: str
    source_url: str
    published_at: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    stockly_alignment: list[str] = Field(default_factory=list)
    doc_id: str = ""
    doc_title: str = ""
    is_new_since_last_run: bool = True


class ScoreBreakdown(BaseModel):
    base_signal_score: float
    breadth_bonus: float
    source_diversity_bonus: float
    cross_source_confirmation_bonus: float
    raw_total: float
    final_score: float
    tier_cap_applied: Optional[str] = None
    formula_summary: str
    per_signal_contributions: list[dict[str, Any]] = Field(default_factory=list)


class CompanyRecord(BaseModel):
    rank: int = 0
    canonical_key: str
    company: str
    aliases: list[str] = Field(default_factory=list)
    domain: Optional[str] = None
    location: Optional[str] = None
    industry_naics: Optional[str] = None
    sic_code: Optional[str] = None
    employee_estimate: Optional[int] = None
    icp_status: Literal["matched", "unverified_size", "filtered_out"] = "matched"
    icp_reason: str = ""
    score: float = 0.0
    tier: TierType = "Watch"
    signal_count: int = 0
    distinct_signal_count: int = 0
    top_signals: list[str] = Field(default_factory=list)
    matched_stockly_modules: list[str] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    date_last_seen: Optional[str] = None
    buyer_persona: str = "VP Supply Chain"
    outreach_angle: str = ""
    score_breakdown: Optional[ScoreBreakdown] = None
    signals: list[SignalMatch] = Field(default_factory=list)


class SourceRunStats(BaseModel):
    source_name: str
    documents_fetched: int = 0
    documents_cached: int = 0
    documents_live: int = 0
    errors: list[str] = Field(default_factory=list)
    retries: int = 0
    duration_ms: int = 0


class RunLog(BaseModel):
    run_id: str
    mode: Literal["on_demand", "single_company", "scheduled_incremental"] = "on_demand"
    query: Optional[str] = None
    region: Optional[str] = None
    started_at: str
    finished_at: Optional[str] = None
    status: Literal["running", "completed", "failed"] = "completed"
    sources_hit: list[str] = Field(default_factory=list)
    source_stats: list[SourceRunStats] = Field(default_factory=list)
    documents_fetched: int = 0
    documents_new: int = 0
    documents_icp_kept: int = 0
    documents_icp_dropped: int = 0
    staffing_dropped: int = 0
    staffing_resolved: int = 0
    matches_total: int = 0
    matches_direct: int = 0
    matches_indirect: int = 0
    rejected_ungrounded_quotes: int = 0
    companies_ranked: int = 0
    llm_provider: str = "local_semantic"
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_cost_usd: float = 0.0
    estimated_cost_per_100_docs_usd: float = 0.0
    errors: list[str] = Field(default_factory=list)


class ScanResult(BaseModel):
    run_log: RunLog
    companies: list[CompanyRecord] = Field(default_factory=list)
    filtered_out_companies: list[dict[str, Any]] = Field(default_factory=list)


class ScanRequest(BaseModel):
    mode: Literal["on_demand", "single_company", "scheduled_incremental"] = "on_demand"
    query: Optional[str] = None
    region: Optional[str] = "US"
    companies: Optional[list[str]] = None
    target_domain: Optional[str] = None
    sources: list[str] = Field(
        default_factory=lambda: ["greenhouse", "ashby", "lever", "sec_edgar", "trade_news"]
    )
    use_cache: bool = True
    use_llm: bool = True
    max_docs_per_source: int = 120
    only_new: bool = False
