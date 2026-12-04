from __future__ import annotations

from backend.models import SignalDefinition, SignalMatch


def generate_sales_handoff(
    company: str,
    matches: list[SignalMatch],
    signal_defs: dict[str, SignalDefinition],
) -> tuple[str, str]:
    """
    Choose the highest-leverage buyer persona and craft an evidence-anchored one-line outreach angle.
    """
    if not matches:
        return "VP Supply Chain", f"Following {company}'s manufacturing operations and ERP planning workflows."

    strength_rank = {"Very high": 5, "High": 4, "Medium-high": 3, "Conditional": 2, "Low": 1}
    top = max(matches, key=lambda m: (strength_rank.get(m.strength, 0), m.confidence))
    sig_def = signal_defs.get(top.signal_id)

    persona = "VP Supply Chain"
    if sig_def and sig_def.buyer_personas:
        persona = sig_def.buyer_personas[0]

    short_quote = top.evidence_quote.strip()
    if len(short_quote) > 95:
        short_quote = short_quote[:92].rstrip() + "..."

    base_angle = sig_def.outreach_angle if sig_def and sig_def.outreach_angle else (
        f"Saw signals around {top.signal_name.lower()}—Stockly plugs into your ERP to automate shortage alerts and inventory planning."
    )
    src_label = top.source_type.replace("_", " ")
    angle = f'[{src_label}: "{short_quote}"] {base_angle}'
    return persona, angle
