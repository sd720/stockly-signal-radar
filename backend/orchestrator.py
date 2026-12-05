from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from backend.cache import DocumentCache, RobotsChecker
from backend.config_loader import (
    load_icp_config,
    load_scoring_config,
    load_signals,
    load_sources_config,
)
from backend.connectors import (
    AshbyConnector,
    GreenhouseConnector,
    LeverConnector,
    SecEdgarConnector,
    TradeNewsConnector,
)
from backend.detection.pipeline import SignalDetectionPipeline
from backend.models import CompanyRecord, RawDocument, RunLog, ScanRequest, ScanResult
from backend.resolution.company_resolver import CompanyResolverAndFilter
from backend.scoring.handoff import generate_sales_handoff
from backend.scoring.scorer import SignalScorer
from backend.storage import ScanStorage


class SignalRadarOrchestrator:
    """End-to-end pipeline: source -> cache -> resolve/ICP -> detect -> score -> output."""

    def __init__(self, storage: Optional[ScanStorage] = None) -> None:
        self.storage = storage or ScanStorage()
        self.cache = DocumentCache()
        self.robots = RobotsChecker()

    def _build_connectors(self, sources_cfg: dict) -> dict:
        return {
            "greenhouse": GreenhouseConnector(self.cache, self.robots, sources_cfg.get("greenhouse", {})),
            "ashby": AshbyConnector(self.cache, self.robots, sources_cfg.get("ashby", {})),
            "lever": LeverConnector(self.cache, self.robots, sources_cfg.get("lever", {})),
            "sec_edgar": SecEdgarConnector(self.cache, self.robots, sources_cfg.get("sec_edgar", {})),
            "trade_news": TradeNewsConnector(self.cache, self.robots, sources_cfg.get("trade_news", {})),
        }

    def run_scan(self, req: ScanRequest) -> ScanResult:
        signals = load_signals()
        sig_map = {s.id: s for s in signals}
        icp_cfg = load_icp_config()
        scoring_cfg = load_scoring_config()
        sources_cfg = load_sources_config()

        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        run_log = RunLog(
            run_id=run_id,
            mode=req.mode,
            query=req.query or req.target_domain,
            region=req.region,
            started_at=datetime.now(timezone.utc).isoformat(),
            status="running",
            sources_hit=list(req.sources),
        )

        connectors = self._build_connectors(sources_cfg)
        all_docs: list[RawDocument] = []
        existing_seen = self.storage.load_seen_doc_ids()
        seen_before = existing_seen if (req.only_new or req.mode == "scheduled_incremental") else set()

        for src_name in req.sources:
            conn = connectors.get(src_name)
            if not conn:
                run_log.errors.append(f"Unknown source connector: {src_name}")
                continue
            try:
                docs, stats = conn.fetch(
                    query=req.query,
                    region=req.region,
                    companies=req.companies,
                    target_domain=req.target_domain,
                    max_docs=req.max_docs_per_source,
                    use_cache=req.use_cache,
                )
                run_log.source_stats.append(stats)
                run_log.errors.extend(stats.errors)
                all_docs.extend(docs)
            except Exception as exc:
                run_log.errors.append(f"{src_name} failed: {exc}")

        run_log.documents_fetched = len(all_docs)

        # Incremental mode filtering
        if req.only_new or req.mode == "scheduled_incremental":
            new_docs = [d for d in all_docs if d.doc_id not in seen_before]
            run_log.documents_new = len(new_docs)
            docs_to_process = new_docs
        else:
            run_log.documents_new = len([d for d in all_docs if d.doc_id not in existing_seen])
            docs_to_process = all_docs

        # Update seen docs store without clobbering prior scans
        if all_docs:
            self.storage.save_seen_doc_ids(existing_seen | {d.doc_id for d in all_docs})

        # Company resolution + staffing agency filtering
        resolver = CompanyResolverAndFilter(icp_cfg)
        buckets, staffing_dropped, staffing_resolved = resolver.resolve_documents(docs_to_process)
        run_log.staffing_dropped = staffing_dropped
        run_log.staffing_resolved = staffing_resolved

        detector = SignalDetectionPipeline(signals)
        scorer = SignalScorer(scoring_cfg)

        # Pre-batch all operational sentences in one pass for local MiniLM embeddings
        if req.use_llm and not detector.llm_client.is_llm_available:
            detector.indirect_detector.local_embedder.precompute_for_docs(
                [d.text for d in docs_to_process]
            )

        company_records: list[CompanyRecord] = []
        filtered_out: list[dict] = []

        for c_key, bucket in buckets.items():
            comp_name = bucket["display_name"]
            domain = bucket["domain"]
            docs: list[RawDocument] = bucket["docs"]

            icp_status, icp_reason, icp_meta = resolver.evaluate_icp(
                company_name=comp_name,
                docs=docs,
                region=req.region,
            )
            if icp_status == "filtered_out":
                run_log.documents_icp_dropped += len(docs)
                filtered_out.append(
                    {
                        "company": comp_name,
                        "domain": domain,
                        "reason": icp_reason,
                        "docs_count": len(docs),
                    }
                )
                continue

            run_log.documents_icp_kept += len(docs)
            company_doc_tuples = [(d, comp_name, domain) for d in docs]
            matches, det_stats = detector.detect_for_company_docs(company_doc_tuples, use_llm=req.use_llm)

            run_log.matches_total += det_stats.matches_total
            run_log.matches_direct += det_stats.matches_direct
            run_log.matches_indirect += det_stats.matches_indirect
            run_log.rejected_ungrounded_quotes += det_stats.rejected_ungrounded_quotes
            run_log.llm_provider = det_stats.llm_provider
            run_log.llm_input_tokens += det_stats.llm_input_tokens
            run_log.llm_output_tokens += det_stats.llm_output_tokens
            run_log.llm_cost_usd = round(run_log.llm_cost_usd + det_stats.llm_cost_usd, 6)

            if not matches:
                continue

            # Deduplicate identical (signal_id, evidence_quote) while keeping distinct evidence
            dedup_map = {}
            for m in matches:
                k = (m.signal_id, m.evidence_quote[:80].lower())
                if k not in dedup_map or m.confidence > dedup_map[k].confidence:
                    dedup_map[k] = m
            unique_matches = sorted(
                dedup_map.values(),
                key=lambda m: (
                    {"Very high": 5, "High": 4, "Medium-high": 3, "Conditional": 2, "Low": 1}.get(m.strength, 0),
                    m.confidence,
                ),
                reverse=True,
            )

            score, tier, breakdown = scorer.score_company(unique_matches)
            persona, outreach_angle = generate_sales_handoff(comp_name, unique_matches, sig_map)

            distinct_signals: list[str] = []
            for m in unique_matches:
                if m.signal_name not in distinct_signals:
                    distinct_signals.append(m.signal_name)

            modules: list[str] = []
            for m in unique_matches:
                for mod in m.stockly_alignment:
                    if mod not in modules:
                        modules.append(mod)

            source_types = sorted({m.source_type for m in unique_matches})
            dates = [m.published_at for m in unique_matches if m.published_at]
            last_seen = max(dates) if dates else datetime.now(timezone.utc).strftime("%Y-%m-%d")

            company_records.append(
                CompanyRecord(
                    canonical_key=c_key,
                    company=comp_name,
                    aliases=bucket["aliases"],
                    domain=domain,
                    location=icp_meta.get("location"),
                    industry_naics=icp_meta.get("naics"),
                    sic_code=icp_meta.get("sic"),
                    employee_estimate=icp_meta.get("employees"),
                    icp_status=icp_status,
                    icp_reason=icp_reason,
                    score=score,
                    tier=tier,
                    signal_count=len(unique_matches),
                    distinct_signal_count=len(distinct_signals),
                    top_signals=distinct_signals[:4],
                    matched_stockly_modules=modules,
                    source_types=source_types,
                    date_last_seen=last_seen,
                    buyer_persona=persona,
                    outreach_angle=outreach_angle,
                    score_breakdown=breakdown,
                    signals=unique_matches,
                )
            )

        # Rank companies descending by score, then distinct signals, then total signals
        company_records.sort(
            key=lambda c: (c.score, c.distinct_signal_count, c.signal_count),
            reverse=True,
        )
        for idx, comp in enumerate(company_records, start=1):
            comp.rank = idx

        run_log.companies_ranked = len(company_records)
        if run_log.documents_icp_kept > 0:
            run_log.estimated_cost_per_100_docs_usd = round(
                (run_log.llm_cost_usd / run_log.documents_icp_kept) * 100.0, 4
            )
        run_log.finished_at = datetime.now(timezone.utc).isoformat()
        run_log.status = "completed"

        result = ScanResult(
            run_log=run_log,
            companies=company_records,
            filtered_out_companies=filtered_out,
        )
        self.storage.save_scan(result)
        return result
