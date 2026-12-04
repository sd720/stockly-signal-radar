from datetime import datetime, timezone

from backend.config_loader import load_scoring_config
from backend.models import SignalMatch
from backend.scoring.scorer import SignalScorer


def _make_match(
    signal_id: str,
    strength: str,
    match_type: str = "direct",
    source_type: str = "job_posting",
    confidence: float = 0.9,
    published_at: str = "2026-11-25",
) -> SignalMatch:
    return SignalMatch(
        company="Acme Mfg",
        domain="acmemfg.com",
        signal_id=signal_id,
        signal_name=signal_id,
        strength=strength,
        match_type=match_type,
        evidence_quote="exact quote from source text",
        source_type=source_type,
        source_name="greenhouse",
        source_url="https://example.com",
        published_at=published_at,
        confidence=confidence,
        reason="Test match",
        stockly_alignment=["Dashboard"],
    )


def test_conditional_and_low_never_reach_hot():
    scorer = SignalScorer(load_scoring_config())
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    matches = [
        _make_match("erp_modernization", "Conditional"),
        _make_match("corporate_ai_initiative", "Low"),
        _make_match("erp_modernization", "Conditional", source_type="sec_filing"),
        _make_match("corporate_ai_initiative", "Low", source_type="news"),
    ]
    score, tier, bd = scorer.score_company(matches, now=now)
    assert tier == "Watch"
    assert bd.tier_cap_applied is not None


def test_breadth_and_source_diversity_outscore_single_repeated_signal():
    scorer = SignalScorer(load_scoring_config())
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)

    repeated = [
        _make_match("manual_daily_shortage_reports", "High", source_type="job_posting")
        for _ in range(3)
    ]
    diverse = [
        _make_match("material_shortages_disrupt_production", "Very high", source_type="job_posting"),
        _make_match("material_shortages_disrupt_production", "Very high", source_type="sec_filing"),
        _make_match("pfep_or_kanban_implementation", "Very high", source_type="job_posting"),
    ]
    s_rep, _, _ = scorer.score_company(repeated, now=now)
    s_div, tier_div, _ = scorer.score_company(diverse, now=now)
    assert s_div > s_rep
    assert tier_div == "Hot"
