from __future__ import annotations

import hashlib
import html
import re
import time
import warnings
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from backend.cache import CACHE_DIR, DocumentCache, RobotsChecker
from backend.models import RawDocument, SourceRunStats

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

_TEXT_MEM_CACHE: dict[str, str] = {}


def clean_html_to_text(raw_html: str) -> str:
    """Convert HTML or escaped HTML into clean sentence-friendly plain text (cached for large docs)."""
    if not raw_html:
        return ""
    digest = hashlib.sha256(raw_html.encode("utf-8", errors="ignore")).hexdigest()[:24]
    if digest in _TEXT_MEM_CACHE:
        return _TEXT_MEM_CACHE[digest]

    disk_path: Optional[Path] = None
    if len(raw_html) > 2_000:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        disk_path = CACHE_DIR / f"txt_{digest}.txt"
        if disk_path.exists():
            try:
                cached_txt = disk_path.read_text(encoding="utf-8")
                _TEXT_MEM_CACHE[digest] = cached_txt
                return cached_txt
            except Exception:
                pass

    unescaped = html.unescape(raw_html)
    soup = BeautifulSoup(unescaped, "lxml")
    for tag in soup(["script", "style", "noscript", "ix:header", "ix:hidden"]):
        tag.decompose()
    for br in soup.find_all(["br", "p", "li", "div", "h1", "h2", "h3", "h4", "tr"]):
        br.append("\n")
    text = soup.get_text(" ", strip=False)
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        norm = re.sub(r"[ \t\r\f\v]+", " ", line).strip()
        if not norm:
            continue
        # Drop raw XBRL taxonomy URI/tag lines from SEC iXBRL filings
        if "fasb.org/" in norm or "xbrl.org/" in norm or "sec.gov/dei/" in norm:
            continue
        cleaned_lines.append(norm)
    result = "\n".join(cleaned_lines)
    _TEXT_MEM_CACHE[digest] = result
    if disk_path is not None:
        try:
            disk_path.write_text(result, encoding="utf-8")
        except Exception:
            pass
    return result


class BaseConnector(ABC):
    name: str = "base"

    def __init__(
        self,
        cache: DocumentCache,
        robots: RobotsChecker,
        config: dict[str, Any],
    ) -> None:
        self.cache = cache
        self.robots = robots
        self.config = config
        self._last_request_ts = 0.0

    def _rate_limit(self) -> None:
        rps = float(self.config.get("rate_limit_rps", 4.0) or 4.0)
        min_interval = 1.0 / max(rps, 0.2)
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_request_ts = time.monotonic()

    def fetch_json_cached(
        self,
        identifier: str,
        url: str,
        headers: Optional[dict[str, str]] = None,
        use_cache: bool = True,
        stats: Optional[SourceRunStats] = None,
        timeout: float = 12.0,
        max_retries: int = 2,
    ) -> tuple[Optional[Any], bool, str]:
        """Return (payload, from_cache, fetched_at)."""
        if use_cache:
            cached = self.cache.get(self.name, identifier)
            if cached is not None:
                return cached.get("payload"), True, cached.get("fetched_at", "")

        if not self.robots.is_allowed(url):
            if stats:
                stats.errors.append(f"robots.txt disallowed: {url}")
            return None, False, ""

        req_headers = {"User-Agent": "StocklySignalRadar/1.0 (gtm-research@analytos.ai)"}
        if headers:
            req_headers.update(headers)

        last_err = None
        for attempt in range(max_retries + 1):
            self._rate_limit()
            try:
                resp = httpx.get(url, headers=req_headers, timeout=timeout, follow_redirects=True)
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < max_retries:
                        if stats:
                            stats.retries += 1
                        time.sleep(0.8 * (attempt + 1))
                        continue
                resp.raise_for_status()
                payload = resp.json()
                rec = self.cache.put(self.name, identifier, payload, url=url)
                return payload, False, rec["fetched_at"]
            except Exception as exc:
                last_err = exc
                if attempt < max_retries:
                    if stats:
                        stats.retries += 1
                    time.sleep(0.5 * (attempt + 1))

        if stats and last_err:
            stats.errors.append(f"{url}: {last_err}")
        return None, False, ""

    def fetch_text_cached(
        self,
        identifier: str,
        url: str,
        headers: Optional[dict[str, str]] = None,
        use_cache: bool = True,
        stats: Optional[SourceRunStats] = None,
        timeout: float = 15.0,
        max_bytes: int = 450_000,
    ) -> tuple[Optional[str], bool, str]:
        if use_cache:
            cached = self.cache.get(self.name, identifier)
            if cached is not None:
                return cached.get("payload"), True, cached.get("fetched_at", "")

        if not self.robots.is_allowed(url):
            if stats:
                stats.errors.append(f"robots.txt disallowed: {url}")
            return None, False, ""

        req_headers = {"User-Agent": "StocklySignalRadar/1.0 (gtm-research@analytos.ai)"}
        if headers:
            req_headers.update(headers)

        self._rate_limit()
        try:
            with httpx.stream("GET", url, headers=req_headers, timeout=timeout, follow_redirects=True) as resp:
                resp.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= max_bytes:
                        break
                text = b"".join(chunks).decode("utf-8", errors="ignore")
            rec = self.cache.put(self.name, identifier, text, url=url)
            return text, False, rec["fetched_at"]
        except Exception as exc:
            if stats:
                stats.errors.append(f"{url}: {exc}")
            return None, False, ""

    @staticmethod
    def matches_filter(
        board: dict[str, Any],
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
    ) -> bool:
        if target_domain:
            td = target_domain.lower().strip().removeprefix("www.")
            bd = (board.get("domain") or "").lower().strip().removeprefix("www.")
            if td and bd and td not in bd and bd not in td:
                return False
        if companies:
            c_lowers = [c.lower().strip() for c in companies if c.strip()]
            name_l = (board.get("company") or "").lower()
            slug_l = (board.get("slug") or "").lower()
            dom_l = (board.get("domain") or "").lower()
            if not any(c in name_l or c in slug_l or c in dom_l for c in c_lowers):
                return False
        return True

    @staticmethod
    def supply_chain_priority(title: str, query: Optional[str] = None) -> int:
        """Score job titles so high-signal planner/materials/inventory roles are scanned before generic ops."""
        t = title.lower()
        tier1 = ["planner", "expedit", "kanban", "pfep", "material control", "inventory", "master schedul", "mrp", "buyer"]
        tier2 = ["supply chain", "material", "procurement", "purchasing", "production control", "scheduler", "erp", "s&op", "siop", "sourcing"]
        tier3 = ["logistics", "warehouse", "operations", "manufacturing", "plant", "vendor", "supplier", "continuous improvement", "lean", "sap", "netsuite", "epicor", "fulfillment"]
        score = 0
        if any(w in t for w in tier1):
            score += 30
        if any(w in t for w in tier2):
            score += 20
        if any(w in t for w in tier3):
            score += 10
        if query:
            q_terms = [w.strip().lower() for w in re.split(r"[\s,]+", query) if len(w.strip()) > 2]
            if any(w in t for w in q_terms):
                score += 25
        return score

    @staticmethod
    def is_supply_chain_relevant(title: str, query: Optional[str] = None) -> bool:
        """Keep operations/supply-chain/manufacturing-planning/ERP jobs so we scan high-signal postings cleanly."""
        return BaseConnector.supply_chain_priority(title, query) > 0

    @abstractmethod
    def fetch(
        self,
        query: Optional[str] = None,
        region: Optional[str] = None,
        companies: Optional[list[str]] = None,
        target_domain: Optional[str] = None,
        max_docs: int = 120,
        use_cache: bool = True,
    ) -> tuple[list[RawDocument], SourceRunStats]:
        raise NotImplementedError
