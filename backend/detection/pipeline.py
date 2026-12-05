from __future__ import annotations

from dataclasses import dataclass, field

from backend.detection.direct import DirectSignalDetector
from backend.detection.indirect import IndirectSignalDetector
from backend.detection.llm_client import SignalLLMClient
from backend.models import RawDocument, SignalDefinition, SignalMatch


@dataclass
class DetectionStats:
    matches_total: int = 0
    matches_direct: int = 0
    matches_indirect: int = 0
    rejected_ungrounded_quotes: int = 0
    llm_provider: str = "local_semantic"
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_cost_usd: float = 0.0


class SignalDetectionPipeline:
    """Runs fast direct keyword pass + indirect classifier + cross-posting patterns + grounding gate."""

    def __init__(self, signals: list[SignalDefinition], llm_client: SignalLLMClient | None = None) -> None:
        self.signals = signals
        self.llm_client = llm_client or SignalLLMClient()
        self.direct_detector = DirectSignalDetector(signals)
        self.indirect_detector = IndirectSignalDetector(signals, llm_client=self.llm_client)

    def detect_for_company_docs(
        self,
        company_docs: list[tuple[RawDocument, str, str | None]],
        use_llm: bool = True,
    ) -> tuple[list[SignalMatch], DetectionStats]:
        if use_llm and self.llm_client.is_llm_available:
            active_prov = self.llm_client.active_provider
        elif self.indirect_detector.local_embedder._get_model() is not None:
            active_prov = "local_minilm_l6_v2"
        else:
            active_prov = "local_semantic"
        stats = DetectionStats(llm_provider=active_prov)
        all_matches: list[SignalMatch] = []

        for doc, comp_name, domain in company_docs:
            direct_matches = self.direct_detector.detect(doc, comp_name, domain)
            direct_ids = {m.signal_id for m in direct_matches}

            indirect_matches, rejected, usage = self.indirect_detector.detect_doc(
                doc=doc,
                company_name=comp_name,
                domain=domain,
                already_direct_ids=direct_ids,
                use_llm=use_llm,
            )
            stats.rejected_ungrounded_quotes += rejected
            stats.llm_input_tokens += usage.input_tokens
            stats.llm_output_tokens += usage.output_tokens
            stats.llm_cost_usd = round(stats.llm_cost_usd + usage.cost_usd, 6)

            all_matches.extend(direct_matches)
            all_matches.extend(indirect_matches)

        # Cross-posting pattern detection across all job postings for this company
        existing_ids = {m.signal_id for m in all_matches}
        if "difficulty_hiring_experienced_planners" not in existing_ids:
            pattern_matches = self.indirect_detector.detect_cross_posting_patterns(company_docs)
            all_matches.extend(pattern_matches)

        stats.matches_total = len(all_matches)
        stats.matches_direct = sum(1 for m in all_matches if m.match_type == "direct")
        stats.matches_indirect = sum(1 for m in all_matches if m.match_type == "indirect")
        return all_matches, stats
