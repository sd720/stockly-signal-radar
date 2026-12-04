from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from backend.models import ScanRequest
from backend.orchestrator import SignalRadarOrchestrator
from backend.storage import ScanStorage


def main() -> None:
    parser = argparse.ArgumentParser(description="Stockly Signal Radar CLI")
    parser.add_argument("--mode", choices=["on_demand", "single_company", "scheduled_incremental"], default="on_demand")
    parser.add_argument("--query", default=None)
    parser.add_argument("--region", default="US")
    parser.add_argument("--domain", default=None)
    parser.add_argument("--sources", default="greenhouse,ashby,lever,sec_edgar,trade_news")
    parser.add_argument("--max-docs", type=int, default=200)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--save-sample", action="store_true", help="Commit outputs/sample_run*.csv & json")
    args = parser.parse_args()

    storage = ScanStorage()
    orch = SignalRadarOrchestrator(storage=storage)
    req = ScanRequest(
        mode=args.mode,
        query=args.query,
        region=args.region,
        target_domain=args.domain,
        sources=[s.strip() for s in args.sources.split(",") if s.strip()],
        use_cache=not args.no_cache,
        use_llm=not args.no_llm,
        max_docs_per_source=args.max_docs,
        only_new=(args.mode == "scheduled_incremental"),
    )
    result = orch.run_scan(req)

    strong_companies = [
        c for c in result.companies
        if any(s.strength in ("Very high", "High") for s in c.signals)
    ]
    print(f"Run ID: {result.run_log.run_id}")
    print(f"Documents fetched: {result.run_log.documents_fetched} (kept: {result.run_log.documents_icp_kept}, dropped: {result.run_log.documents_icp_dropped})")
    print(f"Matches: {result.run_log.matches_total} (direct={result.run_log.matches_direct}, indirect={result.run_log.matches_indirect})")
    print(f"Companies ranked: {len(result.companies)} | With >=1 Very high/High signal: {len(strong_companies)}")
    for s in result.run_log.source_stats:
        print(f"  Source {s.source_name}: {s.documents_fetched} docs ({s.documents_cached} cached, {s.documents_live} live), {len(s.errors)} errs, {s.duration_ms}ms")

    print("\nTop 15 Ranked Companies:")
    for c in result.companies[:15]:
        print(f"  #{c.rank:2d} [{c.tier:5s}] {c.company:28s} | score={c.score:5.2f} | sigs={c.distinct_signal_count} ({c.signal_count}) | srcs={','.join(c.source_types)}")

    if args.save_sample:
        out_dir = ROOT / "outputs"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "sample_run_companies.csv").write_text(storage.companies_to_csv(result.companies), encoding="utf-8")
        (out_dir / "sample_run_signals.csv").write_text(storage.signals_to_csv(result.companies), encoding="utf-8")
        (out_dir / "sample_run.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
        print(f"\nSaved sample outputs to {out_dir}")


if __name__ == "__main__":
    main()
