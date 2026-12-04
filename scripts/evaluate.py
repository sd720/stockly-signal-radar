from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config_loader import load_icp_config, load_signals
from backend.detection.pipeline import SignalDetectionPipeline
from backend.models import RawDocument
from backend.resolution.company_resolver import CompanyResolverAndFilter


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
    }


def run_evaluation(use_llm: bool = False) -> dict:
    eval_path = ROOT / "data" / "eval" / "labeled_documents.json"
    with open(eval_path, "r", encoding="utf-8") as f:
        items = json.load(f)

    signals = load_signals()
    icp_cfg = load_icp_config()
    resolver = CompanyResolverAndFilter(icp_cfg)
    pipeline = SignalDetectionPipeline(signals)

    direct_tp = direct_fp = direct_fn = 0
    indirect_tp = indirect_fp = indirect_fn = 0
    negatives_total = 0
    negatives_correct = 0
    failure_cases: list[dict] = []
    per_doc_results: list[dict] = []

    for item in items:
        doc = RawDocument(
            doc_id=item["doc_id"],
            source_name=item["source_name"],
            source_type=item["source_type"],
            source_url=f"https://example.com/{item['doc_id']}",
            company_raw=item["company_raw"],
            domain_hint=item.get("domain_hint"),
            location_raw=item.get("location_raw"),
            title=item["title"],
            text=item["text"],
            published_at="2026-11-15",
            fetched_at="2026-12-04T00:00:00Z",
            metadata=item.get("metadata", {}),
        )

        # Run full ICP + staffing gate just like production!
        buckets, st_drop, _ = resolver.resolve_documents([doc])
        predicted_matches = []
        icp_status = "staffing_dropped" if st_drop > 0 else "kept"
        if buckets:
            bucket = next(iter(buckets.values()))
            comp_name = bucket["display_name"]
            domain = bucket["domain"]
            status, reason, _ = resolver.evaluate_icp(comp_name, bucket["docs"], region="US")
            icp_status = status
            if status != "filtered_out":
                predicted_matches, _ = pipeline.detect_for_company_docs([(doc, comp_name, domain)], use_llm=use_llm)

        expected = item.get("expected", [])
        if not expected:
            negatives_total += 1
            if not predicted_matches:
                negatives_correct += 1

        exp_set = {(e["signal_id"], e["match_type"]) for e in expected}
        pred_set = {(m.signal_id, m.match_type) for m in predicted_matches}

        # Exact (signal_id, match_type) accounting + separate direct/indirect P/R
        for sid, mtype in pred_set:
            if (sid, mtype) in exp_set:
                if mtype == "direct":
                    direct_tp += 1
                else:
                    indirect_tp += 1
            else:
                if mtype == "direct":
                    direct_fp += 1
                else:
                    indirect_fp += 1

        for sid, mtype in exp_set:
            if (sid, mtype) not in pred_set:
                if mtype == "direct":
                    direct_fn += 1
                else:
                    indirect_fn += 1

        fps = sorted(list(pred_set - exp_set))
        fns = sorted(list(exp_set - pred_set))
        if fps or fns:
            failure_cases.append(
                {
                    "doc_id": item["doc_id"],
                    "company": item["company_raw"],
                    "title": item["title"],
                    "text_excerpt": item["text"][:220],
                    "icp_status": icp_status,
                    "expected": expected,
                    "predicted": [
                        {
                            "signal_id": m.signal_id,
                            "match_type": m.match_type,
                            "quote": m.evidence_quote,
                            "confidence": m.confidence,
                        }
                        for m in predicted_matches
                    ],
                    "false_positives": fps,
                    "false_negatives": fns,
                    "note": item.get("note", ""),
                }
            )

        per_doc_results.append(
            {
                "doc_id": item["doc_id"],
                "icp_status": icp_status,
                "expected_count": len(expected),
                "predicted_count": len(predicted_matches),
                "exact_match": not (fps or fns),
            }
        )

    direct_metrics = _prf(direct_tp, direct_fp, direct_fn)
    indirect_metrics = _prf(indirect_tp, indirect_fp, indirect_fn)
    overall_metrics = _prf(
        direct_tp + indirect_tp,
        direct_fp + indirect_fp,
        direct_fn + indirect_fn,
    )

    summary = {
        "total_documents": len(items),
        "positive_documents": len(items) - negatives_total,
        "negative_documents": negatives_total,
        "negative_pass_rate": round(negatives_correct / negatives_total, 4) if negatives_total else 1.0,
        "direct_metrics": direct_metrics,
        "indirect_metrics": indirect_metrics,
        "overall_metrics": overall_metrics,
        "failure_cases_count": len(failure_cases),
        "failure_cases": failure_cases,
        "per_doc_results": per_doc_results,
    }

    out_path = ROOT / "outputs" / "evaluation_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


if __name__ == "__main__":
    res = run_evaluation(use_llm=False)
    print(f"Evaluated {res['total_documents']} documents ({res['positive_documents']} pos, {res['negative_documents']} neg)")
    print("Negatives clean pass rate:", res["negative_pass_rate"])
    print("Direct:", res["direct_metrics"])
    print("Indirect:", res["indirect_metrics"])
    print("Overall:", res["overall_metrics"])
    print(f"Failure cases ({res['failure_cases_count']}):")
    for fc in res["failure_cases"]:
        print(f" - {fc['doc_id']} ({fc['company']}): FP={fc['false_positives']} FN={fc['false_negatives']}")
