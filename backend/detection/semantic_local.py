from __future__ import annotations

import logging
import re
from typing import Any, Optional

from backend.models import SignalDefinition

logger = logging.getLogger(__name__)

# Domain terms that distinguish real supply-chain/manufacturing context from generic HR/CNC/SaaS sentences
OPS_CONTEXT_TERMS = {
    "inventory", "shortage", "shortages", "stockout", "stockouts", "material", "materials",
    "supplier", "suppliers", "vendor", "vendors", "po", "pos", "purchase order", "orders",
    "planner", "planners", "planning", "scheduler", "schedule", "schedules", "mrp", "erp",
    "kanban", "pfep", "two-bin", "replenishment", "safety stock", "lead time", "lead times",
    "expedite", "expediting", "freight", "air cargo", "working capital", "bom", "sku", "skus",
    "backorder", "excess", "obsolete", "parts", "components", "assembly", "production", "shop",
    "dock", "delivery", "deliveries", "shipment", "shipments", "spreadsheet", "excel",
}

NEGATION_CUES = ("rather than", "instead of", "no longer", "do not review", "not review")


class LocalEmbeddingClassifier:
    """
    Zero-API-key neural semantic classifier powered by local sentence-transformers/all-MiniLM-L6-v2.
    Reads descriptions and indirect_cues directly from config/signals.yaml so newly added signals
    work automatically without editing code.
    """

    _shared_model = None
    _model_load_attempted = False
    _sent_emb_cache: dict[str, Any] = {}

    def __init__(self, signals: list[SignalDefinition], threshold: float = 0.64) -> None:
        self.signals = signals
        self.sig_map = {s.id: s for s in signals}
        self.threshold = threshold
        self._cue_texts: list[str] = []
        self._cue_signal_ids: list[str] = []
        self._cue_embeddings = None

        for sig in signals:
            cues = list(sig.indirect_cues or [])
            if sig.description:
                cues.append(sig.description)
            for cue in cues:
                self._cue_texts.append(cue)
                self._cue_signal_ids.append(sig.id)

    @classmethod
    def _get_model(cls):
        if cls._shared_model is not None:
            return cls._shared_model
        if cls._model_load_attempted:
            return None
        cls._model_load_attempted = True
        try:
            from sentence_transformers import SentenceTransformer

            cls._shared_model = SentenceTransformer(
                "sentence-transformers/all-MiniLM-L6-v2",
                local_files_only=True,
            )
            return cls._shared_model
        except Exception as exc:
            logger.debug("Local MiniLM model unavailable: %s", exc)
            return None

    def _ensure_cue_embeddings(self):
        model = self._get_model()
        if model is None:
            return None
        if self._cue_embeddings is None and self._cue_texts:
            self._cue_embeddings = model.encode(
                self._cue_texts,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        return model

    @staticmethod
    def _has_ops_context(sentence: str) -> bool:
        sl = sentence.lower()
        words = set(re.findall(r"[a-z0-9-]+", sl))
        if words & OPS_CONTEXT_TERMS:
            return True
        return any(t in sl for t in ("purchase order", "safety stock", "lead time", "working capital", "air cargo", "two-bin"))

    def precompute_for_docs(self, texts: list[str]) -> None:
        """Batch-encode all operational sentences across a scan in a single forward pass."""
        model = self._ensure_cue_embeddings()
        if model is None:
            return
        from backend.detection.grounding import split_sentences_with_spans

        all_sents: list[str] = []
        seen: set[str] = set()
        for txt in texts:
            for s, _, _ in split_sentences_with_spans(txt or ""):
                if (
                    s not in seen
                    and s not in self._sent_emb_cache
                    and 28 <= len(s) <= 450
                    and self._has_ops_context(s)
                    and not any(neg in s.lower() for neg in NEGATION_CUES)
                ):
                    seen.add(s)
                    all_sents.append(s)
        if not all_sents:
            return
        new_embs = model.encode(
            all_sents,
            batch_size=64,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        for s, emb in zip(all_sents, new_embs):
            self._sent_emb_cache[s] = emb

    def classify_sentences(
        self,
        sentences: list[str],
        skip_signal_ids: set[str],
    ) -> list[tuple[str, str, float, str]]:
        """
        Returns list of (signal_id, sentence, confidence, reason) for sentences exceeding similarity threshold.
        """
        model = self._ensure_cue_embeddings()
        if model is None or self._cue_embeddings is None:
            return []

        candidates = [
            s for s in sentences
            if 28 <= len(s) <= 450
            and self._has_ops_context(s)
            and not any(neg in s.lower() for neg in NEGATION_CUES)
        ]
        if not candidates:
            return []

        from sentence_transformers import util

        uncached = [s for s in candidates if s not in self._sent_emb_cache]
        if uncached:
            new_embs = model.encode(
                uncached,
                batch_size=64,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            for s, emb in zip(uncached, new_embs):
                self._sent_emb_cache[s] = emb

        import torch
        sent_embs = torch.stack([torch.as_tensor(self._sent_emb_cache[s]) for s in candidates])
        sim_matrix = util.cos_sim(sent_embs, self._cue_embeddings)

        best_per_signal: dict[str, tuple[str, float, str]] = {}
        for s_idx, sent in enumerate(candidates):
            scores = sim_matrix[s_idx]
            for c_idx, val in enumerate(scores):
                score = float(val)
                sig_id = self._cue_signal_ids[c_idx]
                if sig_id in skip_signal_ids:
                    continue
                if sig_id == "difficulty_hiring_experienced_planners" and not any(
                    w in sent.lower() for w in ("hire", "hiring", "recruit", "talent", "role", "repost", "openings", "ramp")
                ):
                    continue
                # Slightly stricter threshold for Weak (Conditional/Low) signals to protect precision
                sig = self.sig_map[sig_id]
                req_thresh = self.threshold + (0.06 if sig.strength in ("Conditional", "Low") else 0.0)
                if score >= req_thresh:
                    conf = min(0.88, round(0.62 + (score - req_thresh) * 1.1, 2))
                    reason = (
                        f"Semantic similarity ({score:.2f}) to {sig.name.lower()} workflow cues."
                    )
                    prev = best_per_signal.get(sig_id)
                    if prev is None or conf > prev[1]:
                        best_per_signal[sig_id] = (sent, conf, reason)

        return [(sig_id, sent, conf, reason) for sig_id, (sent, conf, reason) in best_per_signal.items()]
