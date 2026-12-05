from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from backend.detection.grounding import split_sentences_with_spans, verify_quote_in_source
from backend.detection.llm_client import LLMUsage, SignalLLMClient
from backend.detection.semantic_local import LocalEmbeddingClassifier
from backend.models import RawDocument, SignalDefinition, SignalMatch


RuleFn = Callable[[str], Optional[tuple[float, str]]]


def _has_any(text_l: str, terms: list[str]) -> bool:
    for t in terms:
        if len(t) <= 4 and t.isalnum():
            if re.search(rf"\b{re.escape(t)}\b", text_l):
                return True
        elif t in text_l:
            return True
    return False


def _rx(text_l: str, pattern: str) -> bool:
    return bool(re.search(pattern, text_l))


def _build_local_indirect_rules() -> dict[str, list[tuple[Callable[[str], bool], float, str]]]:
    """High-precision sentence-level indirect pain indicators."""
    return {
        "material_shortages_disrupt_production": [
            (
                lambda s: _has_any(s, ["line-down", "line down", "line stop", "work-center starvation", "assembly lines", "blocked production"])
                and _has_any(s, ["component", "part", "stockout", "missing", "material", "shortage", "wip", "inventory"]),
                0.86,
                "Protecting assembly lines from missing parts indicates material shortages disrupting production.",
            ),
            (
                lambda s: _has_any(s, ["material constraint", "component availability", "raw material availability", "part stockout", "supply constraint", "component shortages"])
                and _has_any(s, ["production", "output", "build", "deliveries", "schedule", "shop floor", "downtime", "supplier risks", "capacity"]),
                0.83,
                "Material availability constraints impacting build schedules indicate shortage-driven disruption.",
            ),
        ],
        "excess_inventory_and_shortages_coexist": [
            (
                lambda s: _has_any(s, ["excess", "slow-moving", "dead stock", "obsolete", "carrying cost", "inventory imbalance", "bloated"])
                and _has_any(s, ["stockout", "shortage", "backorder", "awaiting parts", "missing parts", "critical assemblies"]),
                0.86,
                "Describes simultaneous slow-moving/excess stock and critical component stockouts.",
            ),
        ],
        "safety_stock_and_lead_times_reviewed_periodically": [
            (
                lambda s: _has_any(s, ["safety stock", "buffer stock", "min-max", "min/max", "reorder point", "lead time", "mrp parameter"])
                and _has_any(s, ["tune", "reset", "recalculate", "adjust", "refresh", "update", "spreadsheet", "item master", "erp", "variability"]),
                0.84,
                "Manually tuning ERP safety stock, min-max levels, or vendor lead times implies periodic manual parameter reviews.",
            ),
        ],
        "supplier_delays_require_manual_investigation": [
            (
                lambda s: _has_any(s, ["past-due po", "past due po", "late vendor", "late supplier", "open purchase order", "delayed receipt", "supplier ship delay", "supplier delay"])
                and _has_any(s, ["work order", "job", "slip", "at risk", "impact", "downstream", "assembly", "production", "due date", "customer shipment"]),
                0.87,
                "Tracing late supplier POs to affected work orders or slipping jobs implies manual order-impact investigation.",
            ),
        ],
        "pfep_or_kanban_implementation": [
            (
                lambda s: _has_any(s, ["point-of-use replenishment", "two-bin", "two bin", "line-side supermarket", "water-spider", "water spider", "pull-based", "visual pull", "container sizing", "line-side presentation"]),
                0.88,
                "Point-of-use replenishment, two-bin, or supermarket loops represent Kanban/PFEP execution.",
            ),
        ],
        "inventory_reduction_mandate": [
            (
                lambda s: (
                    _has_any(s, ["working capital", "inventory turns", "days inventory", "dio", "right-size"])
                    and _has_any(s, ["inventory", "stock", "working capital", "turns", "dio"])
                    and _has_any(s, ["free up", "improve", "reduce", "release cash", "fill rate", "on-time", "otd", "efficiency", "optimization", "service"])
                )
                or (
                    _has_any(s, ["inventory", "stock levels"])
                    and _has_any(s, ["service levels", "service level", "carrying cost", "inventory, and cost"])
                    and _has_any(s, ["balancing", "balance", "reduce", "optimize"])
                ),
                0.84,
                "Mandate to improve inventory turns or balance inventory against service levels points to an inventory optimization mandate.",
            ),
        ],
        "manual_daily_shortage_reports": [
            (
                lambda s: _has_any(s, ["hot list", "short parts", "clear-to-build", "clear to build", "ctb", "critical parts tracker", "missing components"])
                and _has_any(s, ["morning", "daily", "standup", "huddle", "excel", "spreadsheet", "publish", "compile", "own", "export"]),
                0.86,
                "Owning a daily hot list or clear-to-build spreadsheet is a manual daily shortage report.",
            ),
        ],
        "emergency_purchases_expediting": [
            (
                lambda s: _has_any(s, ["premium freight", "air charter", "air freight", "expedited freight", "expedite fee", "broker buy", "spot buy", "rush tooling", "priority freight", "material expeditor"])
                or (_has_any(s, ["expediting", "expedite"]) and _has_any(s, ["supplier follow-up", "on-time delivery", "protect ship", "past-due", "late"])),
                0.85,
                "Using premium freight, spot buys, or dedicated expediting implies reactive supply recovery.",
            ),
        ],
        "confirmed_dates_differ_from_requested_dates": [
            (
                lambda s: _has_any(s, ["order confirmation", "order acknowledgement", "order acknowledgment", "promise date", "committed ship date", "dock date", "vendor acknowledgement"])
                and _has_any(s, ["reconcile", "push-out", "push out", "pull-in", "slip", "discrepanc", "need-by", "need date", "mrp", "update erp"]),
                0.85,
                "Reconciling supplier promise/dock dates against MRP need-by dates indicates confirmed vs. requested date drift.",
            ),
        ],
        "frequent_production_schedule_revisions": [
            (
                lambda s: _has_any(s, ["re-sequence", "resequence", "re-plan", "replan", "schedule churn", "realign mrp", "adjust the master schedule", "adapt shop floor schedule"])
                and _has_any(s, ["work order", "master schedule", "shop floor", "part availability", "late material", "rush customer", "weekly", "daily", "constantly", "real time"]),
                0.84,
                "Continuously re-sequencing work orders as material availability shifts implies frequent schedule revisions.",
            ),
        ],
        "increasing_product_variety": [
            (
                lambda s: _has_any(s, ["engineering change order", "ecos", "configurable bill", "multi-level bom", "configure-to-order", "product mix", "product variety", "sku proliferation"])
                and _has_any(s, ["bom", "sku", "skus", "product line", "product variety", "custom configuration", "shorter product lifecycle", "expanding", "scaling", "thousands of active", "complex"]),
                0.81,
                "Scaling multi-level BOMs, ECOs, and configurable product mix reflects rising product variety and planning complexity.",
            ),
        ],
        "difficulty_hiring_experienced_planners": [
            (
                lambda s: _has_any(s, ["hit the ground running", "minimal ramp", "5+ years", "7+ years", "seasoned"])
                and _has_any(s, ["material planner", "master scheduler", "production planner", "mrp environment", "erp planning"]),
                0.76,
                "Requiring seasoned MRP planners with minimal ramp time suggests talent scarcity in planning.",
            ),
        ],
        "knowledge_concentrated_in_few_employees": [
            (
                lambda s: _has_any(s, ["undocumented", "institutional memory", "legacy excel", "disparate excel", "informal planner", "long-tenured", "manual spreadsheets", "tribal planning", "tribal knowledge", "senior staff"])
                and _has_any(s, ["planning", "replenishment", "scheduling", "workflow", "succession", "standardiz", "workbook", "spreadsheet", "knowledge"]),
                0.84,
                "Replacing undocumented workflows and legacy Excel workbooks indicates knowledge concentrated in a few employees.",
            ),
        ],
        "erp_modernization": [
            (
                lambda s: _has_any(s, ["sap", "s/4hana", "netsuite", "epicor", "infor", "dynamics 365", "oracle", "plex", "qad", "erp", "enterprise resource planning"])
                and _has_any(s, ["cutover", "data cleanup", "bom migration", "unified enterprise", "business system upgrade", "legacy manufacturing sites"]),
                0.82,
                "BOM migration, MRP cutover, or moving sites onto a unified ERP indicates ERP modernization.",
            ),
        ],
        "corporate_ai_initiative": [
            (
                lambda s: _has_any(s, ["generative ai", "machine learning", "digital transformation", "ai-enabled", "industry 4.0"])
                and _has_any(s, ["explore", "use case", "global operations", "across manufacturing", "analytics", "roadmap"]),
                0.74,
                "Exploring AI or digital transformation across manufacturing operations signals a corporate AI initiative.",
            ),
        ],
    }


class IndirectSignalDetector:
    """Hybrid indirect signal classifier: LLM + local MiniLM embeddings + phrase cues + cross-posting patterns."""

    def __init__(self, signals: list[SignalDefinition], llm_client: Optional[SignalLLMClient] = None) -> None:
        self.signals = signals
        self.sig_map = {s.id: s for s in signals}
        self.llm_client = llm_client or SignalLLMClient()
        self.rules = _build_local_indirect_rules()
        self.local_embedder = LocalEmbeddingClassifier(signals)

    def _select_candidate_excerpt(self, text: str, max_chars: int = 3800) -> str:
        """Keep operational/supply-chain sentences to keep LLM token usage lean & focused."""
        ops_terms = [
            "inventory", "shortage", "material", "supplier", "vendor", "po", "purchase order",
            "planner", "schedule", "kanban", "pfep", "two-bin", "replenish", "safety stock",
            "lead time", "erp", "mrp", "sap", "netsuite", "expedit", "freight", "bom",
            "sku", "working capital", "spreadsheet", "excel", "hot list", "line", "delay",
        ]
        sentences = split_sentences_with_spans(text)
        picked = [s for s, _, _ in sentences if any(t in s.lower() for t in ops_terms)]
        if not picked:
            return text[:max_chars]
        return "\n".join(picked)[:max_chars]

    def detect_doc(
        self,
        doc: RawDocument,
        company_name: str,
        domain: Optional[str],
        already_direct_ids: set[str],
        use_llm: bool = True,
    ) -> tuple[list[SignalMatch], int, LLMUsage]:
        """
        Returns (indirect_matches, rejected_ungrounded_count, llm_usage).
        """
        text = doc.text or ""
        if not text:
            return [], 0, LLMUsage()

        matches: dict[str, SignalMatch] = {}
        rejected_quotes = 0
        usage = LLMUsage()

        # 1. Local semantic sentence pass (fast, deterministic, zero-cost)
        sentences = split_sentences_with_spans(text)
        for sent, _, _ in sentences:
            s_low = sent.lower()
            for sig_id, sig_rules in self.rules.items():
                if sig_id in already_direct_ids:
                    continue
                sig = self.sig_map.get(sig_id)
                if not sig:
                    continue
                for pred, conf, reason in sig_rules:
                    if pred(s_low):
                        verified = verify_quote_in_source(sent, text)
                        if not verified:
                            rejected_quotes += 1
                            continue
                        existing = matches.get(sig_id)
                        if existing is None or conf > existing.confidence:
                            matches[sig_id] = SignalMatch(
                                company=company_name,
                                domain=domain,
                                signal_id=sig.id,
                                signal_name=sig.name,
                                strength=sig.strength,
                                match_type="indirect",
                                evidence_quote=verified,
                                source_type=doc.source_type,
                                source_name=doc.source_name,
                                source_url=doc.source_url,
                                published_at=doc.published_at,
                                confidence=round(conf, 2),
                                reason=reason,
                                stockly_alignment=list(sig.stockly_modules),
                                doc_id=doc.doc_id,
                                doc_title=doc.title,
                            )

        # 2. Local MiniLM neural semantic pass (runs offline with zero API keys, generalizes to paraphrases & new YAML signals)
        if not (use_llm and self.llm_client.is_llm_available):
            skip_ids = set(already_direct_ids) | set(matches.keys())
            sent_texts = [s for s, _, _ in sentences]
            for sig_id, sent, conf, reason in self.local_embedder.classify_sentences(sent_texts, skip_ids):
                verified = verify_quote_in_source(sent, text)
                if not verified:
                    rejected_quotes += 1
                    continue
                sig = self.sig_map[sig_id]
                matches[sig_id] = SignalMatch(
                    company=company_name,
                    domain=domain,
                    signal_id=sig.id,
                    signal_name=sig.name,
                    strength=sig.strength,
                    match_type="indirect",
                    evidence_quote=verified,
                    source_type=doc.source_type,
                    source_name=doc.source_name,
                    source_url=doc.source_url,
                    published_at=doc.published_at,
                    confidence=conf,
                    reason=reason,
                    stockly_alignment=list(sig.stockly_modules),
                    doc_id=doc.doc_id,
                    doc_title=doc.title,
                )

        # 3. Optional external LLM classification on high-signal operational documents
        if use_llm and self.llm_client.is_llm_available:
            excerpt = self._select_candidate_excerpt(text)
            if len(excerpt) >= 80:
                try:
                    llm_items, usage = self.llm_client.classify_indirect(
                        company=company_name,
                        source_type=doc.source_type,
                        excerpt=excerpt,
                        signals=self.signals,
                    )
                    for item in llm_items:
                        sig_id = str(item.get("signal_id") or "").strip()
                        if sig_id in already_direct_ids or sig_id not in self.sig_map:
                            continue
                        raw_quote = str(item.get("evidence_quote") or "")
                        verified = verify_quote_in_source(raw_quote, text)
                        if not verified:
                            rejected_quotes += 1
                            continue
                        sig = self.sig_map[sig_id]
                        conf = float(item.get("confidence") or 0.75)
                        conf = max(0.0, min(1.0, conf))
                        if conf < 0.60:
                            continue
                        reason = str(item.get("reason") or f"Inferred {sig.name.lower()} from {doc.source_type}.").strip()
                        existing = matches.get(sig_id)
                        if existing is None or conf > existing.confidence:
                            matches[sig_id] = SignalMatch(
                                company=company_name,
                                domain=domain,
                                signal_id=sig.id,
                                signal_name=sig.name,
                                strength=sig.strength,
                                match_type="indirect",
                                evidence_quote=verified,
                                source_type=doc.source_type,
                                source_name=doc.source_name,
                                source_url=doc.source_url,
                                published_at=doc.published_at,
                                confidence=round(conf, 2),
                                reason=reason,
                                stockly_alignment=list(sig.stockly_modules),
                                doc_id=doc.doc_id,
                                doc_title=doc.title,
                            )
                except Exception:
                    # Gracefully preserve local matches if external LLM call fails
                    pass

        return list(matches.values()), rejected_quotes, usage

    def detect_cross_posting_patterns(
        self,
        company_docs: list[tuple[RawDocument, str, Optional[str]]],
        now: Optional[datetime] = None,
    ) -> list[SignalMatch]:
        """
        Detects cross-posting patterns across job postings for a single company:
        - Difficulty hiring experienced planners:
          1) Several planner/buyer/scheduler roles open at once (>= 3 roles), OR
          2) A planner role reposted/open for >= 90 days.
        """
        sig = self.sig_map.get("difficulty_hiring_experienced_planners")
        if not sig:
            return []

        now_dt = now or datetime.now(timezone.utc)
        planner_title_rx = re.compile(
            r"(?i)\b(material\s+planner|production\s+planner|supply\s+planner|demand\s+planner|"
            r"master\s+scheduler|master\s+planner|supply\s+chain\s+planner|inventory\s+planner|"
            r"manufacturing\s+scheduler|material\s+expedit\w*|buyer\s*/\s*planner)\b"
        )
        exclude_title_rx = re.compile(r"(?i)\b(indirect|capex|intern|software|it\s|facilities|maintenance)\b")

        planner_docs: list[tuple[RawDocument, str, Optional[str]]] = []
        aged_90_doc: Optional[tuple[RawDocument, str, Optional[str], int]] = None

        for doc, comp_name, dom in company_docs:
            if doc.source_type != "job_posting":
                continue
            if planner_title_rx.search(doc.title) and not exclude_title_rx.search(doc.title):
                planner_docs.append((doc, comp_name, dom))
                pub_str = (doc.metadata.get("first_published") or doc.published_at or "")[:10]
                if pub_str:
                    try:
                        pub_dt = datetime.strptime(pub_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                        age_days = (now_dt - pub_dt).days
                        if age_days >= 90 and (aged_90_doc is None or age_days > aged_90_doc[3]):
                            aged_90_doc = (doc, comp_name, dom, age_days)
                    except Exception:
                        pass

        results: list[SignalMatch] = []
        if aged_90_doc is not None:
            doc, comp_name, dom, age_days = aged_90_doc
            verified = verify_quote_in_source(doc.title, doc.text) or doc.title
            if verify_quote_in_source(verified, doc.text):
                results.append(
                    SignalMatch(
                        company=comp_name,
                        domain=dom,
                        signal_id=sig.id,
                        signal_name=sig.name,
                        strength=sig.strength,
                        match_type="indirect",
                        evidence_quote=verified,
                        source_type=doc.source_type,
                        source_name=doc.source_name,
                        source_url=doc.source_url,
                        published_at=doc.published_at,
                        confidence=0.84,
                        reason=f"Cross-posting pattern: planner role '{doc.title}' has remained open/reposted for {age_days} days (>= 90 days).",
                        stockly_alignment=list(sig.stockly_modules),
                        doc_id=doc.doc_id,
                        doc_title=doc.title,
                    )
                )
        elif len(planner_docs) >= 3:
            doc, comp_name, dom = planner_docs[0]
            verified = verify_quote_in_source(doc.title, doc.text) or doc.title
            if verify_quote_in_source(verified, doc.text):
                titles_preview = ", ".join(d.title for d, _, _ in planner_docs[:3])
                results.append(
                    SignalMatch(
                        company=comp_name,
                        domain=dom,
                        signal_id=sig.id,
                        signal_name=sig.name,
                        strength=sig.strength,
                        match_type="indirect",
                        evidence_quote=verified,
                        source_type=doc.source_type,
                        source_name=doc.source_name,
                        source_url=doc.source_url,
                        published_at=doc.published_at,
                        confidence=0.80,
                        reason=f"Cross-posting pattern: {len(planner_docs)} planner/supply roles open simultaneously ({titles_preview}).",
                        stockly_alignment=list(sig.stockly_modules),
                        doc_id=doc.doc_id,
                        doc_title=doc.title,
                    )
                )

        return results
