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


HIGH_PAIN_KEYWORDS = [
    "shortage", "shortages", "expedit", "safety stock", "excess inventory",
    "obsolete", "supplier delay", "supply constraint", "working capital",
    "inventory turns", "disruption", "disruptions", "kanban", "pfep",
    "stockout", "lead time", "lead times", "erp",
]


def _extract_relevant_paragraphs(text: str, keywords: list[str], max_chars: int = 7500) -> str:
    """Keep highest-signal operational paragraphs from 10-K/10-Q filings, skipping Safe Harbor boilerplate."""
    paragraphs = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) >= 50]
    scored: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for idx, p in enumerate(paragraphs):
        if p in seen:
            continue
        pl = p.lower()
        if any(bp in pl for bp in BOILERPLATE_PHRASES):
            continue
        hi_hits = sum(1 for kw in HIGH_PAIN_KEYWORDS if kw in pl)
        gen_hits = sum(1 for kw in keywords if kw in pl)
        score = hi_hits * 4 + gen_hits
        if score > 0:
            seen.add(p)
            scored.append((score, idx, p))

    if scored:
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen: list[tuple[int, str]] = []
        total = 0
        for _, idx, p in scored:
            chosen.append((idx, p))
            total += len(p) + 1
            if total >= max_chars:
                break
        chosen.sort(key=lambda x: x[0])
        return "\n".join(p for _, p in chosen)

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
            "recent": (payload.get("filings") or {}).get("recent") or {},
        }

    @staticmethod
    def _extract_employee_count(plain_text: str) -> Optional[int]:
        patterns = [
            r"(?i)(?:headcount\s+was|comprise|approximately|about|roughly|total\s+of|employed|had|employ|employs)\s+([\d,]{2,7})\s+(?:full[- ]time\s+(?:and\s+part[- ]time\s+)?|global\s+|total\s+)?(?:employees|individuals|associates|team\s+members|personnel|people)",
            r"(?i)\b([\d,]{2,7})\s+(?:full[- ]time\s+)?employees,\s+(?:of\s+whom|including)",
            r"(?i)workforce\s+(?:of|totaled|consisted\s+of)\s+(?:approximately\s+)?([\d,]{2,7})\s+(?:employees|people|associates)",
        ]
        for pat in patterns:
            m = re.search(pat, plain_text)
            if m:
                try:
                    val = int(m.group(1).replace(",", ""))
                    if 5 <= val <= 2_000_000:
                        return val
                except Exception:
                    pass
        return None

    def _resolve_10k_employee_count(
        self,
        cik: str,
        meta: dict,
        use_cache: bool,
        stats: SourceRunStats,
    ) -> Optional[int]:
        """When a hit came from a 10-Q or Exhibit, check the latest 10-K in submissions for headcount."""
        cik10 = cik.zfill(10)
        cached_emp = self.cache.get(self.name, f"emp10k_{cik10}")
        if use_cache and cached_emp is not None:
            return cached_emp.get("payload")

        recent = meta.get("recent") or {}
        forms = recent.get("form") or []
        adshs = recent.get("accessionNumber") or []
        pdocs = recent.get("primaryDocument") or []
        emp_val: Optional[int] = None
        for idx, form in enumerate(forms):
            if form in ("10-K", "10-K/A") and idx < len(adshs) and idx < len(pdocs):
                adsh_nodash = adshs[idx].replace("-", "")
                pdoc = pdocs[idx]
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh_nodash}/{pdoc}"
                raw_10k, _, _ = self.fetch_text_cached(
                    identifier=f"emp_src_{adsh_nodash}_{pdoc}",
                    url=url,
                    headers=self._headers(),
                    use_cache=use_cache,
                    stats=stats,
                    max_bytes=2_400_000,
                )
                if raw_10k:
                    plain_10k = clean_html_to_text(raw_10k)
                    emp_val = self._extract_employee_count(plain_10k)
                break

        self.cache.put(self.name, f"emp10k_{cik10}", emp_val, url=f"https://data.sec.gov/submissions/CIK{cik10}.json")
        return emp_val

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

        # 1. Cross-source enrichment: fetch latest 10-K for public ATS manufacturing companies
        cross_targets = list(self.config.get("cross_source_ciks", []))
        for tgt in cross_targets:
            if len(docs) >= max_docs:
                break
            cik = str(tgt["cik"]).zfill(10)
            t_dom = (tgt.get("domain") or "").lower().removeprefix("www.")
            if target_domain and t_dom and target_domain.lower().removeprefix("www.") not in t_dom:
                continue
            if companies and not any(c.lower() in (tgt.get("company") or "").lower() for c in companies):
                continue
            meta = self._get_company_meta(cik, use_cache=use_cache, stats=stats)
            recent = meta.get("recent") or {}
            forms_r = recent.get("form") or []
            adshs_r = recent.get("accessionNumber") or []
            pdocs_r = recent.get("primaryDocument") or []
            dates_r = recent.get("filingDate") or []
            for idx, fm in enumerate(forms_r):
                if fm in ("10-K", "10-K/A") and idx < len(adshs_r) and idx < len(pdocs_r):
                    adsh_nd = adshs_r[idx].replace("-", "")
                    pdoc = pdocs_r[idx]
                    fdate = dates_r[idx] if idx < len(dates_r) else None
                    f_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh_nd}/{pdoc}"
                    raw_html, f_cached, f_ts = self.fetch_text_cached(
                        identifier=f"cross10k_{adsh_nd}_{pdoc}",
                        url=f_url,
                        headers=self._headers(),
                        use_cache=use_cache,
                        stats=stats,
                        max_bytes=1_500_000,
                    )
                    if raw_html:
                        plain = clean_html_to_text(raw_html)
                        emp_est = self._extract_employee_count(plain) or tgt.get("employees")
                        excerpt = _extract_relevant_paragraphs(plain, self.SIGNAL_KEYWORDS, max_chars=7500)
                        if len(excerpt) >= 80:
                            seen_ciks.add(cik)
                            comp_disp = tgt.get("company") or meta.get("name") or f"CIK {cik}"
                            docs.append(
                                RawDocument(
                                    doc_id=f"sec_cross_{adsh_nd}_{pdoc}",
                                    source_name=self.name,
                                    source_type="sec_filing",
                                    source_url=f_url,
                                    company_raw=comp_disp,
                                    domain_hint=tgt.get("domain") or meta.get("domain"),
                                    location_raw=meta.get("location") or "United States",
                                    title=f"{comp_disp} Form {fm} ({fdate or 'Recent'})",
                                    text=excerpt,
                                    published_at=fdate,
                                    fetched_at=f_ts,
                                    from_cache=f_cached,
                                    metadata={
                                        "cik": cik,
                                        "sic": str(meta.get("sic") or tgt.get("sic") or ""),
                                        "sic_description": meta.get("sic_description", ""),
                                        "form": fm,
                                        "tickers": meta.get("tickers", []),
                                        "employee_estimate": emp_est,
                                    },
                                )
                            )
                    break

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
                excerpt = _extract_relevant_paragraphs(plain, self.SIGNAL_KEYWORDS)
                if len(excerpt) < 80:
                    continue

                meta = self._get_company_meta(cik, use_cache=use_cache, stats=stats)
                emp_est = self._extract_employee_count(plain)
                if emp_est is None:
                    emp_est = self._resolve_10k_employee_count(cik, meta, use_cache=use_cache, stats=stats)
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
