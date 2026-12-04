from backend.detection.grounding import extract_sentence_for_span, verify_quote_in_source


def test_exact_quote_passes():
    src = "As Material Planner, you will own the morning hot list of short parts for production and coordinate with buyers."
    q = "own the morning hot list of short parts for production"
    assert verify_quote_in_source(q, src) == q


def test_whitespace_wrapped_quote_resolves_verbatim():
    src = "Responsibilities:\n- Prepare the   daily shortage\nreport for operations."
    q = "Prepare the daily shortage report for operations."
    verified = verify_quote_in_source(q, src)
    assert verified is not None
    assert verified in src


def test_paraphrased_or_hallucinated_quote_rejected():
    src = "Manage supplier relationships and purchase orders in NetSuite."
    hallucinated = "Expedite critical materials and run daily shortage meetings"
    assert verify_quote_in_source(hallucinated, src) is None


def test_extract_sentence_for_span_returns_verbatim_slice():
    src = "Intro line.\nLead our Kanban and PFEP rollout across 3 plants in Ohio.\nClosing line."
    idx = src.index("Kanban")
    sent = extract_sentence_for_span(src, idx, idx + 6)
    assert sent in src
    assert "Kanban and PFEP rollout" in sent
