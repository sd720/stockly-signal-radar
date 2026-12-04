from __future__ import annotations

import email.utils
import re
import time
from typing import Optional

import feedparser

from backend.connectors.base import BaseConnector, clean_html_to_text
from backend.models import RawDocument, SourceRunStats


class TradeNewsConnector(BaseConnector):
    """Fetches public manufacturing trade publication RSS feeds (Manufacturing Dive, Supply Chain Dive)."""

    name = "trade_news"

    @staticmethod
    def _extract_company_from_title(title: str) -> str:
        clean = re.sub(r"\s+-\s+[^-]+$", "", title).strip()
        m = re.match(
            r"^([A-Z][A-Za-z0-9&.'-]+(?:\s+[A-Z][A-Za-z0-9&.'-]+){0,2})\s+"
            r"(?:announces|reports|faces|expands|launches|cuts|reduces|invests|struggles|implements|plans|opens|closes|taps|names|sees|to\s+)",
            clean,
        )
        if m:
            candidate = m.group(1).strip()
            generic = {
                "US", "The", "How", "Why", "New", "Global", "Supply", "Manufacturing",
                "Factory", "Manufacturers", "Companies", "Automakers", "Retailers",
            }
            if candidate not in generic and len(candidate) > 2:
                return candidate
        return ""

    def fetch(
        self,
        query: Optional[str] = None,
        region: Optional[str] = None,
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
        max_docs: int = 30,
        use_cache: bool = True,
    ) -> tuple[list[RawDocument], SourceRunStats]:
        t0 = time.monotonic()
        stats = SourceRunStats(source_name=self.name)
        if not self.config.get("enabled", True):
            return [], stats

        feeds = list(
            self.config.get(
                "feeds",
                [
                    {"name": "Manufacturing Dive", "url": "https://www.manufacturingdive.com/feeds/news/"},
                    {"name": "Supply Chain Dive", "url": "https://www.supplychaindive.com/feeds/news/"},
                ],
            )
        )

        docs: list[RawDocument] = []
        seen_links: set[str] = set()

        for feed_cfg in feeds:
            if len(docs) >= max_docs:
                break
            url = feed_cfg["url"]
            xml_text, from_cache, fetched_at = self.fetch_text_cached(
                identifier=f"rss_{feed_cfg['name']}",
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
                summary = clean_html_to_text(entry.get("summary") or entry.get("description") or "")
                full_text = f"{title}\n{summary}".strip()

                if query and query.lower() not in full_text.lower():
                    continue
                if target_domain:
                    brand = target_domain.lower().removeprefix("www.").split(".")[0]
                    if brand not in full_text.lower():
                        continue

                company_guess = ""
                if companies:
                    for c in companies:
                        if c.lower() in full_text.lower():
                            company_guess = c
                            break
                    if not company_guess:
                        continue
                else:
                    company_guess = self._extract_company_from_title(title)

                if not company_guess:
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
                        metadata={"publisher": feed_cfg["name"]},
                    )
                )

        stats.documents_fetched = len(docs)
        stats.documents_cached = sum(1 for d in docs if d.from_cache)
        stats.documents_live = stats.documents_fetched - stats.documents_cached
        stats.duration_ms = int((time.monotonic() - t0) * 1000)
        return docs, stats
