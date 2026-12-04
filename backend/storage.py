from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Optional

from backend.config_loader import PROJECT_ROOT
from backend.models import CompanyRecord, RunLog, ScanResult

RUNS_DIR = PROJECT_ROOT / "data" / "runs"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


class ScanStorage:
    def __init__(self, runs_dir: Path = RUNS_DIR, outputs_dir: Path = OUTPUTS_DIR) -> None:
        self.runs_dir = runs_dir
        self.outputs_dir = outputs_dir
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        self.seen_path = self.runs_dir / "seen_docs.json"

    def load_seen_doc_ids(self) -> set[str]:
        if not self.seen_path.exists():
            return set()
        try:
            with open(self.seen_path, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()

    def save_seen_doc_ids(self, doc_ids: set[str]) -> None:
        with open(self.seen_path, "w", encoding="utf-8") as f:
            json.dump(sorted(doc_ids), f, indent=2)

    def save_scan(self, result: ScanResult) -> None:
        run_path = self.runs_dir / f"{result.run_log.run_id}.json"
        latest_path = self.runs_dir / "latest_scan.json"
        payload = result.model_dump()
        with open(run_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        with open(latest_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    def load_latest_scan(self) -> Optional[ScanResult]:
        for path in [self.runs_dir / "latest_scan.json", self.outputs_dir / "sample_run.json"]:
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        return ScanResult(**json.load(f))
                except Exception:
                    continue
        return None

    def load_scan(self, run_id: str) -> Optional[ScanResult]:
        path = self.runs_dir / f"{run_id}.json"
        if not path.exists():
            return None
        with open(path, "r", encoding="utf-8") as f:
            return ScanResult(**json.load(f))

    def list_runs(self) -> list[RunLog]:
        logs: list[RunLog] = []
        for p in sorted(self.runs_dir.glob("run_*.json"), reverse=True):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                logs.append(RunLog(**data["run_log"]))
            except Exception:
                continue
        if not logs:
            sample = self.load_latest_scan()
            if sample:
                logs.append(sample.run_log)
        return logs[:25]

    @staticmethod
    def companies_to_csv(companies: list[CompanyRecord]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "rank",
                "company",
                "domain",
                "location",
                "industry_naics",
                "sic_code",
                "employee_estimate",
                "icp_status",
                "score",
                "tier",
                "signal_count",
                "distinct_signal_count",
                "top_signals",
                "matched_stockly_modules",
                "source_types",
                "date_last_seen",
                "buyer_persona",
                "outreach_angle",
                "top_evidence_quote",
                "top_source_url",
                "score_formula",
            ]
        )
        for c in companies:
            top_sig = c.signals[0] if c.signals else None
            writer.writerow(
                [
                    c.rank,
                    c.company,
                    c.domain or "",
                    c.location or "",
                    c.industry_naics or "",
                    c.sic_code or "",
                    c.employee_estimate or "",
                    c.icp_status,
                    c.score,
                    c.tier,
                    c.signal_count,
                    c.distinct_signal_count,
                    " | ".join(c.top_signals),
                    " | ".join(c.matched_stockly_modules),
                    " | ".join(c.source_types),
                    c.date_last_seen or "",
                    c.buyer_persona,
                    c.outreach_angle,
                    top_sig.evidence_quote if top_sig else "",
                    top_sig.source_url if top_sig else "",
                    c.score_breakdown.formula_summary if c.score_breakdown else "",
                ]
            )
        return buf.getvalue()

    @staticmethod
    def signals_to_csv(companies: list[CompanyRecord]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "rank",
                "company",
                "domain",
                "tier",
                "company_score",
                "signal_id",
                "signal_name",
                "strength",
                "match_type",
                "confidence",
                "evidence_quote",
                "reason",
                "source_type",
                "source_name",
                "source_url",
                "published_at",
                "stockly_alignment",
            ]
        )
        for c in companies:
            for s in c.signals:
                writer.writerow(
                    [
                        c.rank,
                        c.company,
                        c.domain or "",
                        c.tier,
                        c.score,
                        s.signal_id,
                        s.signal_name,
                        s.strength,
                        s.match_type,
                        s.confidence,
                        s.evidence_quote,
                        s.reason,
                        s.source_type,
                        s.source_name,
                        s.source_url,
                        s.published_at or "",
                        " | ".join(s.stockly_alignment),
                    ]
                )
        return buf.getvalue()
