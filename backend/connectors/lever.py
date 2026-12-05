from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Optional

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


class LeverConnector(BaseConnector):
    name = "lever"

    def _fetch_board(
        self,
        board: dict,
        query: Optional[str],
        use_cache: bool,
        stats: SourceRunStats,
    ) -> list[RawDocument]:
        slug = board["slug"]
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        payload, from_cache, fetched_at = self.fetch_json_cached(
            identifier=f"board_{slug}",
            url=url,
            use_cache=use_cache,
            stats=stats,
            timeout=15.0,
        )
        if not payload or not isinstance(payload, list):
            return []

        docs: list[RawDocument] = []
        relevant = sorted(
            [j for j in payload if self.is_supply_chain_relevant(j.get("text", ""), query)],
            key=lambda j: self.supply_chain_priority(j.get("text", ""), query),
            reverse=True,
        )[:25]
        others = [j for j in payload if j not in relevant][:2]
        for job in relevant + others:
            title = (job.get("text") or "").strip()
            parts = [job.get("descriptionPlain") or clean_html_to_text(job.get("description") or "")]
            for lst in job.get("lists", []):
                heading = lst.get("text") or ""
                body = clean_html_to_text(lst.get("content") or "")
                if heading or body:
                    parts.append(f"{heading}\n{body}".strip())
            addl = job.get("additionalPlain") or clean_html_to_text(job.get("additional") or "")
            if addl:
                parts.append(addl)
            text = "\n".join(p for p in parts if p).strip()
            if not text:
                continue

            cats = job.get("categories") or {}
            loc = cats.get("location") or board.get("location") or "United States"
            created_ms = job.get("createdAt")
            pub_date = None
            if created_ms:
                try:
                    pub_date = datetime.fromtimestamp(created_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                except Exception:
                    pub_date = None

            docs.append(
                RawDocument(
                    doc_id=f"lv_{slug}_{job.get('id')}",
                    source_name=self.name,
                    source_type="job_posting",
                    source_url=job.get("hostedUrl") or url,
                    company_raw=board.get("company") or slug,
                    domain_hint=board.get("domain"),
                    location_raw=loc,
                    title=title,
                    text=f"{title}\n{text}",
                    published_at=pub_date,
                    fetched_at=fetched_at,
                    from_cache=from_cache,
                    metadata={
                        "board_slug": slug,
                        "board_location": board.get("location"),
                        "naics": board.get("naics"),
                        "employee_estimate": board.get("employees"),
                        "department": cats.get("department"),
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
        with ThreadPoolExecutor(max_workers=4) as pool:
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
