from backend.config_loader import load_signals
from backend.detection.pipeline import SignalDetectionPipeline
from backend.models import RawDocument


def test_cross_posting_pattern_detects_multiple_planner_roles():
    signals = load_signals()
    pipeline = SignalDetectionPipeline(signals)
    docs = []
    for idx, title in enumerate(["Material Planner I", "Senior Production Planner", "Master Scheduler"]):
        docs.append(
            (
                RawDocument(
                    doc_id=f"p_{idx}",
                    source_name="greenhouse",
                    source_type="job_posting",
                    source_url=f"https://example.com/{idx}",
                    company_raw="Acme Mfg",
                    domain_hint="acmemfg.com",
                    location_raw="Austin, TX",
                    title=title,
                    text=f"{title}\nCoordinate work order schedules in SAP.",
                    published_at="2026-11-20",
                    fetched_at="2026-12-04T00:00:00Z",
                ),
                "Acme Mfg",
                "acmemfg.com",
            )
        )
    matches, _ = pipeline.detect_for_company_docs(docs, use_llm=False)
    assert any(m.signal_id == "difficulty_hiring_experienced_planners" and m.match_type == "indirect" for m in matches)


def test_cross_posting_pattern_detects_90_day_repost():
    signals = load_signals()
    pipeline = SignalDetectionPipeline(signals)
    doc = RawDocument(
        doc_id="old_1",
        source_name="greenhouse",
        source_type="job_posting",
        source_url="https://example.com/old",
        company_raw="Acme Mfg",
        domain_hint="acmemfg.com",
        location_raw="Austin, TX",
        title="Material Planner",
        text="Material Planner\nMaintain MRP master schedules.",
        published_at="2026-07-01",
        fetched_at="2026-12-04T00:00:00Z",
        metadata={"first_published": "2026-07-01"},
    )
    matches, _ = pipeline.detect_for_company_docs([(doc, "Acme Mfg", "acmemfg.com")], use_llm=False)
    assert any(m.signal_id == "difficulty_hiring_experienced_planners" and ">= 90 days" in m.reason for m in matches)
