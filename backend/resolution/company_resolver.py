from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Optional

from backend.models import RawDocument


LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "l.l.c", "ltd", "limited", "corp",
    "corporation", "co", "company", "holdings", "holding", "group",
    "plc", "lp", "llp", "gmbh", "sa", "usa", "us", "the",
}

ABBREV_MAP = {
    "mfg": "manufacturing",
    "mfr": "manufacturing",
    "manuf": "manufacturing",
    "ind": "industries",
    "inds": "industries",
    "tech": "technologies",
    "sys": "systems",
    "equip": "equipment",
    "elec": "electronics",
    "eng": "engineering",
    "mat": "materials",
    "svcs": "services",
}


def canonicalize_company_name(name: str) -> str:
    """Normalize company names so 'ACME Mfg. Inc.' and 'Acme Manufacturing' match."""
    if not name:
        return ""
    s = name.lower().strip()
    s = re.sub(r"[,\.\'\"()\[\]/&]+", " ", s)
    s = s.replace("proto labs", "protolabs")
    tokens = [t for t in s.split() if t]
    expanded = [ABBREV_MAP.get(t, t) for t in tokens]
    cleaned = [t for t in expanded if t not in LEGAL_SUFFIXES]
    if not cleaned:
        cleaned = expanded
    return " ".join(cleaned).strip()


def clean_display_name(name: str) -> str:
    """Produce a tidy display name while preserving capitalization."""
    s = re.sub(r"\s+", " ", (name or "").strip())
    return s


def sic_to_naics_prefix(sic: Optional[str]) -> Optional[str]:
    if not sic or not str(sic).isdigit():
        return None
    val = int(sic)
    if 2000 <= val <= 2399 or 3100 <= val <= 3199:
        return "31"
    if 2400 <= val <= 2999 or 3200 <= val <= 3299:
        return "32"
    if 3000 <= val <= 3099:
        return "326"
    if 3300 <= val <= 3999:
        return "33"
    return None


class CompanyResolverAndFilter:
    """Handles staffing agency detection, name/domain entity resolution, and configurable ICP filtering."""

    def __init__(self, icp_config: dict[str, Any]) -> None:
        self.cfg = icp_config
        self.icp = icp_config.get("icp", {})
        self.staffing_cfg = icp_config.get("staffing_agencies", {})
        self.known_staffing = [n.lower() for n in self.staffing_cfg.get("known_names", [])]
        self.client_patterns = [
            re.compile(p) for p in self.staffing_cfg.get("client_extraction_patterns", [])
        ]
        self.us_states_abbr = set((self.icp.get("us_states") or {}).keys())
        self.us_states_full = {v.lower() for v in (self.icp.get("us_states") or {}).values()}
        self.us_indicators = [x.lower() for x in self.icp.get("us_indicators", [])]
        self.mfg_keywords = [x.lower() for x in self.icp.get("manufacturing_keywords", [])]
        self.excluded_industries = [x.lower() for x in self.icp.get("excluded_industries", [])]

    def handle_staffing_agency(self, doc: RawDocument) -> tuple[str, str]:
        """
        Inspects whether doc comes from a staffing agency.
        Returns (status, resolved_company_name) where status is:
          - 'ok': not a staffing agency
          - 'resolved': staffing agency resolved to client name
          - 'drop': staffing agency with no identifiable client
        """
        comp_low = (doc.company_raw or "").lower()
        text_low = (doc.text or "").lower()
        is_staffing = any(s in comp_low for s in self.known_staffing)
        if not is_staffing and doc.source_type == "job_posting":
            if any(cue in text_low for cue in ["our client, a ", "for our client", "client company:", "contract-to-hire"]):
                is_staffing = True

        if not is_staffing:
            return "ok", doc.company_raw

        for pat in self.client_patterns:
            m = pat.search(doc.text or "")
            if m:
                candidate = m.group(1).strip(" .,-:")
                if len(candidate) >= 3 and candidate.lower() not in {"a leading", "confidential", "our client"}:
                    return "resolved", candidate

        if self.staffing_cfg.get("drop_unresolved", True):
            return "drop", ""
        return "ok", doc.company_raw

    def is_us_location(self, location: Optional[str], text: str = "") -> bool:
        if not location:
            return False
        loc_l = location.lower().strip()
        # Reject explicit non-US locations unless US is also present
        non_us = [
            "germany", "munich", "berlin", "london", "united kingdom", "uk",
            "france", "paris", "canada", "toronto", "vancouver", "montreal",
            "mexico", "india", "bengaluru", "bangalore", "china", "shanghai",
            "japan", "tokyo", "singapore", "australia", "sydney", "netherlands",
            "ireland", "dublin", "spain", "italy", "poland", "brazil", "emea", "apac",
        ]
        has_us = any(ind in loc_l for ind in self.us_indicators) or any(st in loc_l for st in self.us_states_full)
        if not has_us:
            # Check state abbreviations like ", CA" or "Austin, TX" or "(TX)"
            for abbr in self.us_states_abbr:
                if re.search(rf"(?:,\s*|\(\s*|\b){abbr}(?:\b|\s*\))", location):
                    has_us = True
                    break
        if has_us:
            return True
        if any(nu in loc_l for nu in non_us):
            return False
        # Remote without country often US if US-based board
        if "remote" in loc_l and ("us" in loc_l or "north america" in loc_l):
            return True
        return False

    def evaluate_icp(
        self,
        company_name: str,
        docs: list[RawDocument],
        region: Optional[str] = "US",
    ) -> tuple[str, str, dict[str, Any]]:
        """
        Evaluate whether resolved company matches the configured ICP.
        Returns (icp_status, reason, metadata_dict).
        icp_status in {'matched', 'unverified_size', 'filtered_out'}.
        """
        naics_prefixes = tuple(self.icp.get("naics_prefixes", ["31", "32", "33"]))
        sic_min = int(self.icp.get("sic_min", 2000))
        sic_max = int(self.icp.get("sic_max", 3999))
        emp_min = int(self.icp.get("employee_min", 50))
        emp_max = int(self.icp.get("employee_max", 5000))
        allow_unknown_emp = bool(self.icp.get("allow_unknown_employees", True))

        combined_text = "\n".join((d.title + " " + d.text[:1500]) for d in docs).lower()
        naics = next((str(d.metadata.get("naics")) for d in docs if d.metadata.get("naics")), None)
        sic = next((str(d.metadata.get("sic")) for d in docs if d.metadata.get("sic")), None)
        if not naics and sic:
            naics = sic_to_naics_prefix(sic)
        emp = next((d.metadata.get("employee_estimate") for d in docs if d.metadata.get("employee_estimate") is not None), None)

        # Pick best representative location (prefer US location if company has multiple postings)
        locations = [d.location_raw for d in docs if d.location_raw]
        board_locs = [str(d.metadata.get("board_location")) for d in docs if d.metadata.get("board_location")]
        us_locs = [loc for loc in locations if self.is_us_location(loc)]
        if not us_locs and board_locs:
            us_locs = [loc for loc in board_locs if self.is_us_location(loc)]
        best_loc = us_locs[0] if us_locs else (locations[0] if locations else "United States")

        # 1. Exclusion check (staffing, healthcare providers, pure fintech/SaaS/retail)
        for excl in self.excluded_industries:
            if excl in company_name.lower() or (excl in combined_text and not naics and not sic):
                return "filtered_out", f"Excluded industry keyword matched: '{excl}'", {
                    "naics": naics, "sic": sic, "employees": emp, "location": best_loc
                }

        # 2. Region check (default US)
        if region and region.upper() == "US":
            if locations and not us_locs:
                return "filtered_out", f"Non-US location(s) only: {locations[0]}", {
                    "naics": naics, "sic": sic, "employees": emp, "location": best_loc
                }

        # 3. Manufacturing check (NAICS 31-33, SIC 2000-3999, or manufacturing keywords)
        is_mfg = False
        if naics and naics.startswith(naics_prefixes):
            is_mfg = True
        elif sic and sic.isdigit() and sic_min <= int(sic) <= sic_max:
            is_mfg = True
        else:
            kw_hits = sum(1 for kw in self.mfg_keywords if kw in combined_text)
            if kw_hits >= 2:
                is_mfg = True

        if not is_mfg:
            return "filtered_out", "Does not match manufacturing ICP (NAICS 31-33 / manufacturing keywords)", {
                "naics": naics, "sic": sic, "employees": emp, "location": best_loc
            }

        # 4. Employee count check
        if emp is not None:
            emp_int = int(emp)
            if emp_int < emp_min or emp_int > emp_max:
                return "filtered_out", f"Employee estimate {emp_int} outside ICP range ({emp_min}-{emp_max})", {
                    "naics": naics, "sic": sic, "employees": emp_int, "location": best_loc
                }
            return "matched", "Matches US Manufacturing ICP (NAICS 31-33, size & geography verified)", {
                "naics": naics, "sic": sic, "employees": emp_int, "location": best_loc
            }

        if not allow_unknown_emp:
            return "filtered_out", "Employee count unknown and allow_unknown_employees=false", {
                "naics": naics, "sic": sic, "employees": None, "location": best_loc
            }

        return "unverified_size", "Matches US Manufacturing ICP (headcount not publicly listed in source)", {
            "naics": naics, "sic": sic, "employees": None, "location": best_loc
        }

    def resolve_documents(
        self,
        raw_docs: list[RawDocument],
    ) -> tuple[dict[str, dict[str, Any]], int, int]:
        """
        Resolve documents into unified company buckets, handling staffing agencies and entity merging.
        Returns (company_buckets, staffing_dropped, staffing_resolved).
        Each bucket has: canonical_key, display_name, aliases, domain, docs.
        """
        buckets: dict[str, dict[str, Any]] = {}
        domain_to_key: dict[str, str] = {}
        staffing_dropped = 0
        staffing_resolved = 0

        for doc in raw_docs:
            st_status, resolved_name = self.handle_staffing_agency(doc)
            if st_status == "drop":
                staffing_dropped += 1
                continue
            if st_status == "resolved":
                staffing_resolved += 1

            c_key = canonicalize_company_name(resolved_name)
            if not c_key:
                continue

            dom = (doc.domain_hint or "").lower().strip().removeprefix("www.") or None

            # Merge by domain if already seen
            target_key = None
            if dom and dom in domain_to_key:
                target_key = domain_to_key[dom]
            elif c_key in buckets:
                target_key = c_key
            else:
                # Fuzzy check against existing canonical keys (e.g. "rocket lab" vs "rocket lab usa")
                for existing_key in buckets:
                    if existing_key in c_key or c_key in existing_key:
                        if min(len(existing_key), len(c_key)) >= 5:
                            target_key = existing_key
                            break
                    elif SequenceMatcher(None, existing_key, c_key).ratio() >= 0.88:
                        target_key = existing_key
                        break

            if target_key is None:
                target_key = c_key
                buckets[target_key] = {
                    "canonical_key": target_key,
                    "display_name": clean_display_name(resolved_name),
                    "aliases": [clean_display_name(resolved_name)],
                    "domain": dom,
                    "docs": [],
                }
            else:
                disp = clean_display_name(resolved_name)
                if disp not in buckets[target_key]["aliases"]:
                    buckets[target_key]["aliases"].append(disp)
                # Prefer cleaner/shorter non-all-caps name as display name
                cur_disp = buckets[target_key]["display_name"]
                if cur_disp.isupper() and not disp.isupper():
                    buckets[target_key]["display_name"] = disp
                if dom and not buckets[target_key]["domain"]:
                    buckets[target_key]["domain"] = dom

            if dom:
                domain_to_key[dom] = target_key
            buckets[target_key]["docs"].append(doc)

        return buckets, staffing_dropped, staffing_resolved
