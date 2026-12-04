from __future__ import annotations

import email.utils
import re
import time
from typing import Optional
from urllib.parse import quote

import feedparser

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


class GoogleNewsConnector(BaseConnector):
    name = "google_news"

    @staticmethod
    def _extract_company_from_title(title: str) -> str:
        # Remove trailing " - Publisher"
        clean = re.sub(r"\s+-\s+[^-]+$", "", title).strip()
        # Look for capitalized multi-word entity before action verbs
        m = re.match(
            r"^([A-Z][A-Za-z0-9&.'-]+(?:\s+[A-Z][A-Za-z0-9&.'-]+){0,3})\s+"
            r"(?:announces|reports|faces|expands|launches|cuts|reduces|invests|struggles|implements|to\s+)",
            clean,
        )
        if m:
            candidate = m.group(1).strip()
            generic = {"US", "The", "How", "Why", "New", "Global", "Supply", "Manufacturing"}
            if candidate not in generic and len(candidate) > 2:
                return candidate
        return ""

    def fetch(
        self,
        query: Optional[str] = None,
        region: Optional[str] = None,
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
        max_docs: int = 25,
        use_cache: bool = True,
    ) -> tuple[list[RawDocument], SourceRunStats]:
        t0 = time.monotonic()
        stats = SourceRunStats(source_name=self.name)
        if not self.config.get("enabled", True):
            return [], stats

        queries = list(self.config.get("queries", []))
        if companies:
            queries = [f'"{c}" (manufacturing OR inventory OR shortage OR "supply chain")' for c in companies[:5]]
        elif target_domain:
            brand = target_domain.lower().removeprefix("www.").split(".")[0]
            queries = [f'"{brand}" (manufacturing OR inventory OR shortage OR "supply chain")']
        elif query:
            queries = [f'"{query}" manufacturing'] + queries[:2]

        docs: list[RawDocument] = []
        seen_links: set[str] = set()

        for q in queries:
            if len(docs) >= max_docs:
                break
            url = f"https://news.google.com/rss/search?q={quote(q)}&hl=en-US&gl=US&ceid=US:en"
            xml_text, from_cache, fetched_at = self.fetch_text_cached(
                identifier=f"rss_{q}",
                url=url,
                use_cache=use_cache,
                stats=stats,
                timeout=12.0,
            )
            if not xml_text:
                continue

            feed = feedparser.parse(xml_text)
            for entry in feed.entries:
                if len(docs) >= max_docs:
                    break
                link = entry.get("link") or ""
                if not link or link in seen_links:
                    continue
                seen_links.add(link)

                title = (entry.get("title") or "").strip()
                summary = clean_html_to_text(entry.get("summary") or "")
                full_text = f"{title}\n{summary}".strip()

                company_guess = ""
                if companies:
                    for c in companies:
                        if c.lower() in full_text.lower():
                            company_guess = c
                            break
                if not company_guess:
                    company_guess = self._extract_company_from_title(title)
                if not company_guess:
                    # Skip generic macro articles without an identifiable company
                    continue

                pub_date = None
                if entry.get("published"):
                    try:
                        dt = email.utils.parsedate_to_datetime(entry["published"])
                        pub_date = dt.strftime("%Y-%m-%d")
                    except Exception:
                        pub_date = None

                docs.append(
                    RawDocument(
                        doc_id=f"news_{abs(hash(link))}",
                        source_name=self.name,
                        source_type="news",
                        source_url=link,
                        company_raw=company_guess,
                        location_raw="United States",
                        title=title,
                        text=full_text,
                        published_at=pub_date,
                        fetched_at=fetched_at,
                        from_cache=from_cache,
                        metadata={"publisher": (entry.get("source") or {}).get("title", "")},
                    )
                )

        stats.documents_fetched = len(docs)
        stats.documents_cached = sum(1 for d in docs if d.from_cache)
        stats.documents_live = stats.documents_fetched - stats.documents_cached
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        return docs, stats
