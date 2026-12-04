from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from backend.config_loader import PROJECT_ROOT

CACHE_DIR = PROJECT_ROOT / "data" / "cache"


class DocumentCache:
    """Disk-backed cache of raw fetched responses so runs are reproducible."""

    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def make_key(source_name: str, identifier: str) -> str:
        digest = hashlib.sha256(f"{source_name}:{identifier}".encode("utf-8")).hexdigest()[:24]
        safe_source = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_name)
        return f"{safe_source}_{digest}"

    def _path_for(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, source_name: str, identifier: str) -> Optional[dict[str, Any]]:
        path = self._path_for(self.make_key(source_name, identifier))
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def put(
        self,
        source_name: str,
        identifier: str,
        payload: Any,
        url: str = "",
    ) -> dict[str, Any]:
        key = self.make_key(source_name, identifier)
        record = {
            "cache_key": key,
            "source_name": source_name,
            "identifier": identifier,
            "url": url,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        path = self._path_for(key)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False)
        return record


class RobotsChecker:
    """Caches robots.txt rules per host and checks URL permission."""

    def __init__(self, user_agent: str = "StocklySignalRadar/1.0") -> None:
        self.user_agent = user_agent
        self._parsers: dict[str, Optional[RobotFileParser]] = {}

    def is_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return True
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._parsers:
            robots_url = f"{origin}/robots.txt"
            rp = RobotFileParser()
            try:
                resp = httpx.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent},
                    timeout=4.0,
                    follow_redirects=True,
                )
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    self._parsers[origin] = rp
                else:
                    self._parsers[origin] = None
            except Exception:
                self._parsers[origin] = None
        rp = self._parsers[origin]
        if rp is None:
            return True
        return rp.can_fetch(self.user_agent, url)
