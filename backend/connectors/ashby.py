from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


class AshbyConnector(BaseConnector):
    name = "ashby"

    def _fetch_board(
        self,
        board: dict,
        query: Optional[str],
        use_cache: bool,
        stats: SourceRunStats,
    ) -> list[RawDocument]:
        slug = board["slug"]
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        payload, from_cache, fetched_at = self.fetch_json_cached(
            identifier=f"board_{slug}",
            url=url,
            use_cache=use_cache,
            stats=stats,
            timeout=15.0,
        )
        if not payload:
            return []

        docs: list[RawDocument] = []
        jobs = payload.get("jobs", [])
        relevant = sorted(
            [j for j in jobs if self.is_supply_chain_relevant(j.get("title", ""), query)],
            key=lambda j: self.supply_chain_priority(j.get("title", ""), query),
            reverse=True,
        )[:25]
        others = [j for j in jobs if j not in relevant][:2]
        for job in relevant + others:
            title = (job.get("title") or "").strip()
            raw_html = job.get("descriptionHtml") or job.get("descriptionPlain") or ""
            text = clean_html_to_text(raw_html) if "<" in raw_html else raw_html.strip()
            if not text:
                continue
            loc = job.get("location") or board.get("location") or "United States"
            pub = (job.get("publishedAt") or "")[:10]
            docs.append(
                RawDocument(
                    doc_id=f"ab_{slug}_{job.get('id')}",
                    source_name=self.name,
                    source_type="job_posting",
                    source_url=job.get("jobUrl") or job.get("applyUrl") or url,
                    company_raw=board.get("company") or slug,
                    domain_hint=board.get("domain"),
                    location_raw=loc,
                    title=title,
                    text=f"{title}\n{text}",
                    published_at=pub or None,
                    fetched_at=fetched_at,
                    from_cache=from_cache,
                    metadata={
                        "board_slug": slug,
                        "board_location": board.get("location"),
                        "naics": board.get("naics"),
                        "employee_estimate": board.get("employees"),
                        "department": job.get("department"),
                    },
                )
            )
        return docs

    def fetch(
        self,
        query: Optional[str] = None,
        region: Optional[str] = None,
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
        max_docs: int = 120,
        use_cache: bool = True,
    ) -> tuple[list[RawDocument], SourceRunStats]:
        t0 = time.monotonic()
        stats = SourceRunStats(source_name=self.name)
        if not self.config.get("enabled", True):
            return [], stats

        boards = [
            b for b in self.config.get("boards", [])
            if self.matches_filter(b, companies=companies, target_domain=target_domain)
        ]
        docs: list[RawDocument] = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(self._fetch_board, b, query, use_cache, stats) for b in boards]
            for fut in as_completed(futures):
                try:
                    docs.extend(fut.result())
                except Exception as exc:
                    stats.errors.append(str(exc))

        docs = docs[:max_docs]
        stats.documents_fetched = len(docs)
        stats.documents_cached = sum(1 for d in docs if d.from_cache)
        stats.documents_live = stats.documents_fetched - stats.documents_cached
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        return docs, stats
