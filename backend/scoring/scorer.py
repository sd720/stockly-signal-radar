from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

from backend.models import ScoreBreakdown, SignalMatch, TierType


class SignalScorer:
    """Explainable scoring engine following Stockly Signal Radar rules."""

    def __init__(self, scoring_config: dict[str, Any]) -> None:
        self.cfg = scoring_config
        self.strength_weights: dict[str, float] = scoring_config.get(
            "strength_weights",
            {"Very high": 5.0, "High": 4.0, "Medium-high": 3.0, "Conditional": 1.0, "Low": 0.5},
        )
        self.match_type_mult: dict[str, float] = scoring_config.get(
            "match_type_multipliers", {"direct": 1.0, "indirect": 0.90}
        )
        self.recency_brackets: list[dict[str, Any]] = scoring_config.get("recency_brackets", [])
        self.repeat_decay: float = float(scoring_config.get("repeat_signal_decay", 0.35))
        self.distinct_bonus: float = float(scoring_config.get("distinct_signal_bonus", 2.2))
        self.diversity_mult: float = float(scoring_config.get("diversity_multiplier", 2.5))
        self.cross_source_bonus: float = float(scoring_config.get("same_signal_multi_source_bonus", 1.5))
        self.tiers_cfg: dict[str, Any] = scoring_config.get("tiers", {})

    def recency_multiplier(self, published_at: Optional[str], now: Optional[datetime] = None) -> tuple[float, str]:
        if not published_at:
            return 0.75, "undated (0.75)"
        try:
            pub = datetime.strptime(published_at[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            return 0.75, "undated (0.75)"
        ref = now or datetime.now(timezone.utc)
        days = max(0, (ref - pub).days)
        for bracket in self.recency_brackets:
            if days <= int(bracket["max_days"]):
                return float(bracket["multiplier"]), f"{days}d ({bracket['label']})"
        return 0.30, f"{days}d (>365d)"

    def score_company(
        self,
        matches: list[SignalMatch],
        now: Optional[datetime] = None,
    ) -> tuple[float, TierType, ScoreBreakdown]:
        if not matches:
            bd = ScoreBreakdown(
                base_signal_score=0.0,
                breadth_bonus=0.0,
                source_diversity_bonus=0.0,
                cross_source_confirmation_bonus=0.0,
                raw_total=0.0,
                final_score=0.0,
                formula_summary="No grounded signals detected.",
            )
            return 0.0, "Watch", bd

        # Group matches by signal_id so repeated occurrences decay cleanly
        by_signal: dict[str, list[SignalMatch]] = defaultdict(list)
        all_source_types: set[str] = set()
        for m in matches:
            by_signal[m.signal_id].append(m)
            all_source_types.add(m.source_type)

        base_score = 0.0
        contributions: list[dict[str, Any]] = []
        cross_source_confirmations = 0

        for sig_id, sig_matches in by_signal.items():
            # Sort strongest/highest-confidence first
            scored_items: list[tuple[float, SignalMatch, float, str]] = []
            sig_sources: set[str] = set()
            for m in sig_matches:
                sig_sources.add(m.source_type)
                w = float(self.strength_weights.get(m.strength, 1.0))
                mt = float(self.match_type_mult.get(m.match_type, 0.9))
                rec, rec_label = self.recency_multiplier(m.published_at, now=now)
                raw_item = w * m.confidence * mt * rec
                scored_items.append((raw_item, m, rec, rec_label))

            scored_items.sort(key=lambda x: -x[0])
            for idx, (raw_item, m, rec, rec_label) in enumerate(scored_items):
                rep_factor = 1.0 if idx == 0 else (self.repeat_decay ** idx)
                contrib = round(raw_item * rep_factor, 3)
                base_score += contrib
                contributions.append(
                    {
                        "signal_id": m.signal_id,
                        "signal_name": m.signal_name,
                        "strength": m.strength,
                        "match_type": m.match_type,
                        "weight": self.strength_weights.get(m.strength, 1.0),
                        "confidence": m.confidence,
                        "recency": rec,
                        "recency_note": rec_label,
                        "repeat_factor": round(rep_factor, 2),
                        "contribution": contrib,
                    }
                )
            if len(sig_sources) >= 2:
                cross_source_confirmations += 1

        distinct_count = len(by_signal)
        breadth_bonus = round(self.distinct_bonus * max(0, distinct_count - 1), 3)
        source_diversity_bonus = round(self.diversity_mult * max(0, len(all_source_types) - 1), 3)
        cross_source_bonus = round(self.cross_source_bonus * cross_source_confirmations, 3)

        raw_total = round(base_score + breadth_bonus + source_diversity_bonus + cross_source_bonus, 2)

        # Tier assignment & Hard Rule:
        # Conditional and Low signals on their own can NEVER put a company in the top tier (Hot)
        strong_count = sum(1 for m in matches if m.strength in ("Very high", "High"))
        has_non_weak = any(m.strength in ("Very high", "High", "Medium-high") for m in matches)

        hot_min = float(self.tiers_cfg.get("hot_min_score", 12.0))
        hot_min_strong = int(self.tiers_cfg.get("hot_min_strong_signals", 1))
        warm_min = float(self.tiers_cfg.get("warm_min_score", 5.5))

        tier_cap_applied: Optional[str] = None
        if not has_non_weak:
            # Only Conditional and/or Low signals present
            tier: TierType = "Watch"
            final_score = min(raw_total, warm_min - 0.1)
            tier_cap_applied = "Capped at Watch: only Conditional/Low signals detected."
        elif raw_total >= hot_min and strong_count >= hot_min_strong:
            tier = "Hot"
            final_score = raw_total
        elif raw_total >= warm_min:
            tier = "Warm"
            final_score = raw_total
            if raw_total >= hot_min and strong_count < hot_min_strong:
                tier_cap_applied = "Capped at Warm: requires at least one Very high or High signal for Hot."
        else:
            tier = "Watch"
            final_score = raw_total

        final_score = round(final_score, 2)
        summary = (
            f"Base {round(base_score, 2)} ({len(matches)} matches across {distinct_count} distinct signals) "
            f"+ Breadth {breadth_bonus} + Source Diversity {source_diversity_bonus} "
            f"+ Cross-Source Confirmation {cross_source_bonus} = {final_score}"
        )
        if tier_cap_applied:
            summary += f" [{tier_cap_applied}]"

        breakdown = ScoreBreakdown(
            base_signal_score=round(base_score, 2),
            breadth_bonus=breadth_bonus,
            source_diversity_bonus=source_diversity_bonus,
            cross_source_confirmation_bonus=cross_source_bonus,
            raw_total=raw_total,
            final_score=final_score,
            tier_cap_applied=tier_cap_applied,
            formula_summary=summary,
            per_signal_contributions=contributions,
        )
        return final_score, tier, breakdown
