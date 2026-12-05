from __future__ import annotations

import os
import re
import time
from typing import Optional
from urllib.parse import quote

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


BOILERPLATE_PHRASES = [
    "forward-looking statements",
    "private securities litigation",
    "readers are cautioned",
    "safe harbor",
    "any statements concerning",
    "words such as \"anticipate",
    "cautionary statement",
    "could cause actual results to differ materially",
    "as defined herein",
    "performance objectives may be based",
    "incentive compensation plan",
    "bonus plan",
]


def _extract_relevant_paragraphs(text: str, keywords: list[str], max_chars: int = 5500) -> str:
    """Keep substantive operational paragraphs from 10-K/10-Q filings, skipping Safe Harbor boilerplate."""
    paragraphs = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) >= 50]
    matched: list[str] = []
    seen: set[str] = set()
    for p in paragraphs:
        pl = p.lower()
        if any(bp in pl for bp in BOILERPLATE_PHRASES):
            continue
        if any(kw in pl for kw in keywords):
            if p not in seen:
                seen.add(p)
                matched.append(p)
        if sum(len(x) for x in matched) >= max_chars:
            break
    if matched:
        return "\n".join(matched)
    substantive = [p for p in paragraphs if not any(bp in p.lower() for bp in BOILERPLATE_PHRASES)]
    return "\n".join(substantive[:12])[:max_chars]


class SecEdgarConnector(BaseConnector):
    name = "sec_edgar"

    SIGNAL_KEYWORDS = [
        "shortage", "inventory", "safety stock", "lead time", "supplier",
        "expedit", "working capital", "kanban", "erp", "backlog", "schedule",
        "raw material", "component", "supply chain", "obsolete", "excess",
    ]

    def _headers(self) -> dict[str, str]:
        ua = os.getenv("SEC_USER_AGENT") or self.config.get(
            "user_agent", "StocklySignalRadar/1.0 (gtm-research@analytos.ai)"
        )
        return {"User-Agent": ua}

    @staticmethod
    def _clean_entity_name(display_name: str) -> str:
        # e.g. "Thermon Group Holdings, Inc.  (THR)  (CIK 0001489096)" -> "Thermon Group Holdings, Inc."
        name = re.sub(r"\s*\(CIK\s+\d+\)\s*", "", display_name)
        name = re.sub(r"\s*\([A-Z0-9.\-]{1,10}\)\s*", " ", name)
        return re.sub(r"\s+", " ", name).strip()

    def _get_company_meta(self, cik: str, use_cache: bool, stats: SourceRunStats) -> dict:
        cik10 = cik.zfill(10)
        url = f"https://data.sec.gov/submissions/CIK{cik10}.json"
        payload, _, _ = self.fetch_json_cached(
            identifier=f"sub_{cik10}",
            url=url,
            headers=self._headers(),
            use_cache=use_cache,
            stats=stats,
            timeout=10.0,
        )
        if not payload:
            return {}
        biz = (payload.get("addresses") or {}).get("business") or {}
        city = (biz.get("city") or "").title()
        state = biz.get("stateOrCountry") or ""
        loc = f"{city}, {state}".strip(", ") if (city or state) else "United States"
        website = (payload.get("website") or payload.get("investorWebsite") or "").strip()
        domain = None
        if website:
            domain = re.sub(r"^https?://(www\.)?", "", website.lower()).split("/")[0]
        return {
            "name": payload.get("name") or "",
            "sic": str(payload.get("sic") or ""),
            "sic_description": payload.get("sicDescription") or "",
            "location": loc,
            "domain": domain,
            "tickers": payload.get("tickers") or [],
        }

    def fetch(
        self,
        query: Optional[str] = None,
        region: Optional[str] = None,
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
        max_docs: int = 35,
        use_cache: bool = True,
    ) -> tuple[list[RawDocument], SourceRunStats]:
        t0 = time.monotonic()
        stats = SourceRunStats(source_name=self.name)
        if not self.config.get("enabled", True):
            return [], stats

        # Cap SEC filing downloads per scan to stay polite and fast
        max_docs = min(max_docs, int(self.config.get("max_filings_per_scan", 75)))

        queries = list(self.config.get("queries", []))
        if query:
            queries = [f'"{query}"'] + queries[:2]
        if companies:
            queries = [f'"{c}" ("inventory" OR "shortage" OR "supply chain")' for c in companies[:5]]
        elif target_domain:
            brand = target_domain.lower().removeprefix("www.").split(".")[0]
            queries = [f'"{brand}" ("inventory" OR "shortage" OR "supply chain")']

        forms = ",".join(self.config.get("forms", ["10-K", "10-Q"]))
        seen_ciks: set[str] = set()
        docs: list[RawDocument] = []

        for q in queries:
            if len(docs) >= max_docs:
                break
            url = (
                f"https://efts.sec.gov/LATEST/search-index?q={quote(q)}"
                f"&forms={quote(forms)}&dateRange=custom&startdt=2025-06-01&enddt=2026-12-31"
            )
            payload, from_cache, fetched_at = self.fetch_json_cached(
                identifier=f"efts_{q}_{forms}",
                url=url,
                headers=self._headers(),
                use_cache=use_cache,
                stats=stats,
                timeout=12.0,
            )
            if not payload:
                continue

            hits = payload.get("hits", {}).get("hits", [])
            for hit in hits:
                if len(docs) >= max_docs:
                    break
                src = hit.get("_source", {})
                sics = [str(s) for s in (src.get("sics") or [])]
                mfg_sics = [s for s in sics if s.isdigit() and 2000 <= int(s) <= 3999]
                if not mfg_sics:
                    continue

                ciks = src.get("ciks") or []
                if not ciks:
                    continue
                cik = str(ciks[0]).zfill(10)
                if cik in seen_ciks:
                    continue

                display_names = src.get("display_names") or []
                raw_name = self._clean_entity_name(display_names[0]) if display_names else f"CIK {cik}"

                if companies:
                    if not any(c.lower() in raw_name.lower() for c in companies):
                        continue

                hit_id = hit.get("_id", "")
                if ":" not in hit_id:
                    continue
                adsh, filename = hit_id.split(":", 1)
                adsh_nodash = adsh.replace("-", "")
                cik_int = str(int(cik))
                filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{adsh_nodash}/{filename}"

                raw_html, f_cached, f_ts = self.fetch_text_cached(
                    identifier=f"filing2_{adsh_nodash}_{filename}",
                    url=filing_url,
                    headers=self._headers(),
                    use_cache=use_cache,
                    stats=stats,
                    max_bytes=850_000,
                )
                if not raw_html:
                    continue

                plain = clean_html_to_text(raw_html)
                emp_est = None
                emp_m = re.search(
                    r"(?i)(?:approximately|about|roughly|total\s+of|employed|had)\s+([\d,]{2,7})\s+(?:full[- ]time\s+)?employees",
                    plain,
                )
                if emp_m:
                    try:
                        emp_est = int(emp_m.group(1).replace(",", ""))
                    except Exception:
                        emp_est = None
                excerpt = _extract_relevant_paragraphs(plain, self.SIGNAL_KEYWORDS)
                if len(excerpt) < 80:
                    continue

                meta = self._get_company_meta(cik, use_cache=use_cache, stats=stats)
                company_name = meta.get("name") or raw_name
                if target_domain and meta.get("domain"):
                    if target_domain.lower().removeprefix("www.") not in meta["domain"]:
                        continue

                seen_ciks.add(cik)
                form_type = src.get("form") or "10-K"
                file_date = src.get("file_date")
                docs.append(
                    RawDocument(
                        doc_id=f"sec_{adsh_nodash}_{filename}",
                        source_name=self.name,
                        source_type="sec_filing",
                        source_url=filing_url,
                        company_raw=company_name,
                        domain_hint=meta.get("domain"),
                        location_raw=meta.get("location") or "United States",
                        title=f"{company_name} Form {form_type} ({file_date or 'Recent'})",
                        text=excerpt,
                        published_at=file_date,
                        fetched_at=f_ts or fetched_at,
                        from_cache=from_cache and f_cached,
                        metadata={
                            "cik": cik,
                            "sic": mfg_sics[0],
                            "sic_description": meta.get("sic_description", ""),
                            "form": form_type,
                            "tickers": meta.get("tickers", []),
                            "employee_estimate": emp_est,
                        },
                    )
                )

        stats.documents_fetched = len(docs)
        stats.documents_cached = sum(1 for d in docs if d.from_cache)
        stats.documents_live = stats.documents_fetched - stats.documents_cached
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        return docs, stats
