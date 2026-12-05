from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


class GreenhouseConnector(BaseConnector):
    name = "greenhouse"

    def _fetch_board(
        self,
        board: dict,
        query: Optional[str],
        use_cache: bool,
        stats: SourceRunStats,
    ) -> list[RawDocument]:
        slug = board["slug"]
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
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
        relevant_jobs = sorted(
            [j for j in jobs if self.is_supply_chain_relevant(j.get("title", ""), query)],
            key=lambda j: self.supply_chain_priority(j.get("title", ""), query),
            reverse=True,
        )[:25]
        other_jobs = [j for j in jobs if j not in relevant_jobs][:2]
        for job in relevant_jobs + other_jobs:
            title = job.get("title", "").strip()
            raw_content = job.get("content") or ""
            text = clean_html_to_text(raw_content)
            if not text:
                continue
            loc = (job.get("location") or {}).get("name") or board.get("location") or "United States"
            updated_at = (job.get("updated_at") or job.get("first_published") or "")[:10]
            first_pub = (job.get("first_published") or "")[:10]
            docs.append(
                RawDocument(
                    doc_id=f"gh_{slug}_{job.get('id')}",
                    source_name=self.name,
                    source_type="job_posting",
                    source_url=job.get("absolute_url") or url,
                    company_raw=board.get("company") or slug,
                    domain_hint=board.get("domain"),
                    location_raw=loc,
                    title=title,
                    text=f"{title}\n{text}",
                    published_at=updated_at or None,
                    fetched_at=fetched_at,
                    from_cache=from_cache,
                    metadata={
                        "board_slug": slug,
                        "board_location": board.get("location"),
                        "naics": board.get("naics"),
                        "employee_estimate": board.get("employees"),
                        "first_published": first_pub,
                        "departments": [d.get("name") for d in job.get("departments", []) if d.get("name")],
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
                    board_docs = fut.result()
                    docs.extend(board_docs)
                except Exception as exc:
                    stats.errors.append(str(exc))

        if query:
            q_low = query.lower()
            prioritized = [d for d in docs if q_low in d.text.lower() or q_low in d.title.lower()]
            others = [d for d in docs if d not in prioritized]
            docs = prioritized + others

        docs = docs[:max_docs]
        stats.documents_fetched = len(docs)
        stats.documents_cached = sum(1 for d in docs if d.from_cache)
        stats.documents_live = stats.documents_fetched - stats.documents_cached
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        return docs, stats
