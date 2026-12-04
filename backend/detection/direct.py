from __future__ import annotations

import re
from backend.detection.grounding import extract_sentence_for_span, verify_quote_in_source
from backend.models import RawDocument, SignalDefinition, SignalMatch


class DirectSignalDetector:
    """Fast keyword and regex pass for direct signal mentions driven by signals.yaml."""

    def __init__(self, signals: list[SignalDefinition]) -> None:
        self.signals = signals
        self._compiled: dict[str, list[re.Pattern[str]]] = {
            sig.id: [re.compile(pat) for pat in sig.direct_patterns]
            for sig in signals
        }

    def detect(self, doc: RawDocument, company_name: str, domain: str | None) -> list[SignalMatch]:
        matches: list[SignalMatch] = []
        text = doc.text or ""
        if not text:
            return matches

        for sig in self.signals:
            patterns = self._compiled.get(sig.id, [])
            best_match: SignalMatch | None = None
            for pat in patterns:
                m = pat.search(text)
                if not m:
                    continue
                candidate_quote = extract_sentence_for_span(text, m.start(), m.end())
                verified = verify_quote_in_source(candidate_quote, text)
                if not verified:
                    continue

                # Confidence calibrated by direct pattern specificity & strength
                matched_span_len = m.end() - m.start()
                conf = min(0.97, 0.87 + min(0.08, matched_span_len / 250.0))
                sm = SignalMatch(
                    company=company_name,
                    domain=domain,
                    signal_id=sig.id,
                    signal_name=sig.name,
                    strength=sig.strength,
                    match_type="direct",
                    evidence_quote=verified,
                    source_type=doc.source_type,
                    source_name=doc.source_name,
                    source_url=doc.source_url,
                    published_at=doc.published_at,
                    confidence=round(conf, 2),
                    reason=f"Direct mention of {sig.name.lower()} in {doc.source_type.replace('_', ' ')}.",
                    stockly_alignment=list(sig.stockly_modules),
                    doc_id=doc.doc_id,
                    doc_title=doc.title,
                )
                if best_match is None or sm.confidence > best_match.confidence:
                    best_match = sm
            if best_match is not None:
                matches.append(best_match)

        return matches
