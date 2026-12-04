from __future__ import annotations

import re
from typing import Optional


def verify_quote_in_source(quote: str, source_text: str) -> Optional[str]:
    """
    Strict 'No quote, no signal' verification.
    Returns the exact verbatim substring from source_text if the quote appears
    word-for-word in source_text (allowing only whitespace/newline normalization).
    Returns None if the quote does not appear verbatim in source_text.
    """
    if not quote or not source_text:
        return None

    q = quote.strip().strip('"').strip("'")
    if len(q) < 8:
        return None

    # 1. Exact literal substring check
    idx = source_text.find(q)
    if idx != -1:
        return source_text[idx : idx + len(q)]

    # 2. Whitespace-normalized word-for-word match mapped back to original character offsets
    tokens_with_spans: list[tuple[str, int, int]] = [
        (m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", source_text)
    ]
    if not tokens_with_spans:
        return None

    norm_source = " ".join(tok for tok, _, _ in tokens_with_spans)
    norm_quote = " ".join(q.split())

    pos = norm_source.find(norm_quote)
    if pos == -1:
        # Try case-exact first; only allow single-character boundary punctuation trim, never paraphrasing
        return None

    # Map norm_source character span [pos, pos + len(norm_quote)) back to original source_text span
    cur = 0
    start_orig = None
    end_orig = None
    target_end = pos + len(norm_quote)
    for tok, s_idx, e_idx in tokens_with_spans:
        tok_start = cur
        tok_end = cur + len(tok)
        if start_orig is None and tok_end > pos:
            offset_in_tok = max(0, pos - tok_start)
            start_orig = s_idx + offset_in_tok
        if tok_start < target_end <= tok_end:
            offset_in_tok = target_end - tok_start
            end_orig = s_idx + offset_in_tok
            break
        cur = tok_end + 1  # account for single space joiner

    if start_orig is not None and end_orig is not None and end_orig > start_orig:
        return source_text[start_orig:end_orig]
    return None


def extract_sentence_for_span(source_text: str, match_start: int, match_end: int, max_len: int = 240) -> str:
    """
    Extract a clean, verbatim sentence or bullet slice from source_text covering [match_start, match_end].
    Guaranteed to be an exact slice of source_text.
    """
    if not source_text:
        return ""

    # Search backward for sentence/line boundary
    left_bound = max(0, match_start - 180)
    left_slice = source_text[left_bound:match_start]
    sep_left = max(
        left_slice.rfind("\n"),
        left_slice.rfind(". "),
        left_slice.rfind("! "),
        left_slice.rfind("? "),
        left_slice.rfind("; "),
    )
    if sep_left != -1:
        start = left_bound + sep_left + (1 if left_slice[sep_left] == "\n" else 2)
    else:
        start = left_bound

    # Trim leading whitespace/bullets without losing slice accuracy
    while start < match_start and source_text[start] in " \t\r\n-*•":
        start += 1

    # Search forward for sentence/line boundary
    right_bound = min(len(source_text), match_end + 180)
    right_slice = source_text[match_end:right_bound]
    candidates = [
        p
        for p in (
            right_slice.find("\n"),
            right_slice.find(". "),
            right_slice.find(".\n"),
            right_slice.find("! "),
            right_slice.find("? "),
            right_slice.find("; "),
        )
        if p != -1
    ]
    if candidates:
        first_sep = min(candidates)
        end = match_end + first_sep + (1 if right_slice[first_sep] in ".!?" else 0)
    else:
        end = right_bound

    quote = source_text[start:end].strip()
    if len(quote) > max_len:
        # Keep window centered on match while still being a verbatim slice
        w_start = max(start, match_start - 70)
        w_end = min(end, w_start + max_len)
        quote = source_text[w_start:w_end].strip()
    return quote


def split_sentences_with_spans(text: str) -> list[tuple[str, int, int]]:
    """Split text into verbatim sentence/bullet spans (sentence_text, start, end)."""
    results: list[tuple[str, int, int]] = []
    # Split on newlines or sentence end punctuation followed by whitespace
    pattern = re.compile(r"[^\n.!?]+(?:[.!?](?!\d)|(?=\n|$))?")
    for line_match in re.finditer(r"[^\n]+", text):
        line_start = line_match.start()
        line_text = line_match.group(0)
        # Further split long lines into sentences
        parts = re.split(r"(?<=[.!?])\s+", line_text)
        offset = 0
        for part in parts:
            idx = line_text.find(part, offset)
            if idx == -1:
                continue
            s = line_start + idx
            e = s + len(part)
            cleaned = part.strip(" \t-*•")
            if len(cleaned) >= 15:
                c_idx = text.find(cleaned, s, e + 1)
                if c_idx != -1:
                    results.append((cleaned, c_idx, c_idx + len(cleaned)))
            offset = idx + len(part)
    return results
