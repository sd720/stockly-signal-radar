# Stockly Signal Radar

**An evidence-grounded AI buying-signal intelligence workbench for [Stockly by Analytos Labs](https://analytos.ai).**

Signal Radar scans public manufacturing sources—ATS job boards, SEC EDGAR 10-K/10-Q filings, and manufacturing trade RSS feeds—to surface US manufacturing companies showing direct or implied operational pain on top of their ERP. Every signal is anchored by an exact, verbatim quote verified against the raw document (**"No quote, no signal"**), scored transparently, and paired with a buyer persona and evidence-backed outreach angle.

---

## 1. Architecture Overview (`source → extract → resolve → score → output`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ 1. SOURCE CONNECTORS (Official APIs & Public Feeds + Raw Cache + robots.txt)│
│    • Greenhouse API   • Ashby API   • Lever API                             │
│    • SEC EDGAR EFTS & Submissions   • Trade News RSS (Mfg/Supply Chain Dive)│
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 2. COMPANY RESOLUTION & ICP FILTER (config/icp.yaml)                        │
│    • Staffing agency filter (drop unresolved, resolve named clients)        │
│    • Name & domain canonicalization ("ACME Mfg. Inc." == "Acme Manufacturing")
│    • US Manufacturing ICP gate (NAICS 31–33 / SIC 2000–3999, 50–5,000 emp)  │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 3. HYBRID SIGNAL DETECTION & STRICT GROUNDING (config/signals.yaml)         │
│    • Fast Regex/Keyword Pass (Direct mentions)                              │
│    • Hybrid Indirect Classifier:                                            │
│        - External LLM w/ System Prompt (OpenAI / Gemini / Ollama) OR        │
│        - Offline Neural Semantic Classifier (all-MiniLM-L6-v2 embeddings)   │
│    • Cross-Posting Pattern Detector (>=3 planner roles or >=90d reposted)   │
│    • Verbatim Quote Gate: rejects any match not word-for-word in raw text   │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 4. EXPLAINABLE SCORING & SALES HAND-OFF (config/scoring.yaml)               │
│    • Strength × Confidence × MatchType × Recency (with repeat decay)        │
│    • Breadth Bonus (distinct signals) + Source Diversity + Cross-Source     │
│    • Hard Cap Rule: Conditional/Low alone can NEVER reach Hot (Watch cap)   │
│    • Buyer Persona + Evidence-Anchored Outreach Angle                       │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 5. OUTPUT, OBSERVABILITY & EXPORTS                                          │
│    • FastAPI REST API + React/Tailwind Workbench UI                         │
│    • CSV (companies & signals), JSON, and optional CRM Webhook push         │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Project Layout
- `config/` — Editable YAML files (`signals.yaml`, `icp.yaml`, `scoring.yaml`, `sources.yaml`)
- `backend/connectors/` — Modular source connectors inheriting from `BaseConnector`
- `backend/resolution/` — Company canonicalization, cross-source merging, staffing & ICP filtering
- `backend/detection/` — `direct.py`, `indirect.py`, `llm_client.py`, `grounding.py`, `pipeline.py`
- `backend/scoring/` — `scorer.py` (explainable formula) and `handoff.py` (sales persona & outreach angle)
- `backend/main.py` — FastAPI server (also serves built `frontend/dist` at `/`)
- `frontend/` — React + TypeScript + Vite + Tailwind CSS workbench
- `data/eval/labeled_documents.json` — 48 hand-labeled documents (35 positive, 13 negative)
- `outputs/` — Committed sample run (`sample_run_companies.csv`, `sample_run_signals.csv`, `sample_run.json`) and `evaluation_results.json`

---

## 2. Quickstart

### Prerequisites
- Python 3.11+ (`pip install -r requirements.txt`)
- Node.js 20+ (optional if developing frontend; prebuilt static assets can be served by FastAPI)

### Run the Backend + UI (Single Server)
```bash
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
uvicorn backend.main:app --reload --port 8000
```
Open **http://127.0.0.1:8000** to explore the pre-loaded real sample run, trigger new scans, run single-company domain lookups, inspect run logs, and review the evaluation benchmark.

### CLI Run Modes
```bash
# 1. On-demand full scan across all 5 sources (saves sample outputs)
python scripts/run_scan.py --mode on_demand --max-docs 250 --save-sample

# 2. Single-company domain lookup
python scripts/run_scan.py --mode single_company --domain formlabs.com

# 3. Scheduled incremental refresh (processes only unseen doc_ids since last run)
python scripts/run_scan.py --mode scheduled_incremental

# 4. Run 48-document labeled evaluation benchmark
python scripts/evaluate.py

# 5. Run unit & API tests
pytest -v
```

---

## 3. How to Add or Edit a Signal (No Code Changes)
All 15 Stockly buying signals live in [`config/signals.yaml`](config/signals.yaml). To add or edit a signal:
1. Open `config/signals.yaml` and add a new entry under `signals:`:
   ```yaml
   - id: consignment_inventory_tracking
     name: "Vendor-managed or consignment inventory friction"
     strength: "High"            # Very high | High | Medium-high | Conditional | Low
     weight: 4.0
     stockly_modules: ["Inventory Optimization", "Supplier Collaboration"]
     buyer_personas: ["Materials Manager", "Purchasing Manager"]
     description: "Manual tracking of consignment stock across supplier warehouses."
     direct_patterns:
       - '(?i)\bmanual(?:ly)?\s+track\w*\s+consignment\s+inventory\b'
     indirect_cues:
       - "reconcile supplier-owned stock levels in spreadsheets before invoicing"
     outreach_angle: "Saw your team manages consignment inventory manually—Stockly tracks vendor-held buffers inside your ERP."
   ```
2. Add any optional indirect heuristic predicate in `backend/detection/indirect.py` if running in zero-API-key `local_semantic` mode; when `OPENAI_API_KEY` or `GEMINI_API_KEY` is configured, the LLM classifier reads the new YAML signal definition automatically!

---

## 4. How to Add a Source Connector
Every connector implements `BaseConnector` in `backend/connectors/base.py`:
1. Create `backend/connectors/my_source.py` subclassing `BaseConnector` and implementing `fetch(query, region, companies, target_domain, max_docs, use_cache) -> tuple[list[RawDocument], SourceRunStats]`.
2. Use `self.fetch_json_cached(...)` or `self.fetch_text_cached(...)` so every request automatically checks `robots.txt`, applies polite rate limiting (`rate_limit_rps`), retries transient 429/5xx responses, and caches raw documents in `data/cache/`.
3. Register the connector in `backend/connectors/__init__.py`, `backend/orchestrator.py`, and `config/sources.yaml`.

---

## 5. Scoring Logic
Configured in [`config/scoring.yaml`](config/scoring.yaml):

1. **Per-Match Contribution:**
   `item_score = strength_weight × confidence × match_type_multiplier × recency_multiplier × repeat_decay^k`
   - **Strength weights:** `Very high = 5.0`, `High = 4.0`, `Medium-high = 3.0`, `Conditional = 1.0`, `Low = 0.5`
   - **Match type:** `direct = 1.0`, `indirect = 0.90`
   - **Recency decay:** `<=30d: 1.00`, `31–90d: 0.85`, `91–180d: 0.65`, `181–365d: 0.45`, `>365d: 0.30`
   - **Repeat decay (`0.35^k`):** Repeated matches of the *same* `signal_id` within a company decay rapidly so breadth beats repetition.
2. **Breadth Bonus:** `2.2 × max(0, distinct_signals - 1)`
3. **Source Diversity Bonus:** `2.5 × max(0, distinct_source_types - 1)`
4. **Cross-Source Confirmation Bonus:** `+1.5` per `signal_id` confirmed by `>= 2` distinct source types (e.g., Job Posting + SEC 10-K).
5. **Tier Assignment & Hard Rules:**
   - **Hot:** `score >= 12.0` AND at least 1 `Very high` or `High` signal.
   - **Warm:** `score >= 5.5` (or `>= 12.0` if lacking a Very high/High signal).
   - **Watch:** `< 5.5` — **and hard cap:** companies with **only** `Conditional` and/or `Low` signals are **always capped at `Watch`** (`final_score` capped below Warm threshold) and can never enter `Hot`.

---

## 6. Cost per 100 Documents Processed
Signal Radar tracks token counts with `tiktoken` (`cl100k_base`) and computes USD cost per run in `RunLog`:
- **Default Zero-API-Key Mode (`local_minilm_l6_v2`, offline neural embeddings + phrase rules):** **$0.00 / 100 documents**. Direct regex + sentence-level `all-MiniLM-L6-v2` cosine matching + cross-posting pattern detection run locally in ~1–2s per 100 documents.
- **With External LLM Indirect Classifier (`gpt-4o-mini` or `gemini-2.5-flash`):**
  - Only candidate operational sentences (filtered via `_select_candidate_excerpt`, capped at `3,800` chars ≈ `850` input tokens + ~`280` system/catalog tokens = `~1,130` input tokens and `~140` output tokens per document; non-ops postings are skipped).
  - Across 100 documents (assuming ~65% pass operational pre-filtering = 65 LLM calls):
    - Input: `65 × 1,130 = 73,450 tokens` (`$0.011` at `$0.15/1M`)
    - Output: `65 × 140 = 9,100 tokens` (`$0.0055` at `$0.60/1M`)
    - **Estimated Cost:** **~$0.017 per 100 documents** (~1.7 cents per 100 docs, or **~$0.17 per 1,000 docs**).

---

## 7. Evaluation Summary & Sample Run
See [`EVALUATION.md`](EVALUATION.md) for the full 48-document benchmark breakdown:
- **Direct Matches:** Precision **100.0%**, Recall **96.2%**, F1 **98.0%** (`TP=25, FP=0, FN=1`)
- **Indirect Matches (`local_minilm_l6_v2` + rules):** Precision **85.3%**, Recall **93.5%**, F1 **89.2%** (`TP=29, FP=5, FN=2`)
- **Overall:** Precision **91.5%**, Recall **94.7%**, F1 **93.1%**
- **Negative Clean Pass Rate:** **13/13 (100.0%)**
- **Committed Sample Run (`outputs/sample_run_companies.csv`):** **46 ranked US manufacturing companies** (**44 with `Very high` or `High` signals**), including multi-source confirmation (`job_posting` + `sec_filing` Form 10-K) for `Rocket Lab` and 10-K employee verification across public filers.

---

## 8. Terms-of-Use, `robots.txt` & Design Tradeoffs
- **Public APIs & `robots.txt` Enforcement:** Every HTTP request passes through `RobotsChecker` (`backend/cache.py`). We intentionally **do not scrape LinkedIn** or any gated/login-walled site. When testing Google News RSS (`/rss/search`), our `RobotsChecker` detected `Disallow: /` in `news.google.com/robots.txt`, so we replaced it with **Manufacturing Dive** and **Supply Chain Dive** public RSS feeds (`/feeds/news/` explicitly allowed in `robots.txt`).
- **SEC EDGAR:** Uses official `efts.sec.gov`, `data.sec.gov/submissions/`, and `www.sec.gov/Archives/edgar/data` (explicitly allowed in SEC `robots.txt`) with a descriptive `User-Agent` and `<= 5 req/s` rate limit. `SecEdgarConnector` ranks paragraphs by supply-chain signal density, filters Safe Harbor & Exhibit 10 boilerplate, resolves 10-K employee headcounts via `submissions["filings"]["recent"]`, and enriches public ATS companies via `cross_source_ciks`.
- **ATS Discovery Scope:** Greenhouse, Ashby, and Lever expose per-company public board endpoints rather than a global search index, so board slugs are configured in `config/sources.yaml` (with single-company domain lookup supported via `/api/lookup`).
- **Configurable Unknown-Size Policy:** A few smaller/specialized SEC filers that omit numeric headcount in Item 1 remain tagged `icp_status="unverified_size"` when `allow_unknown_employees: true` in `config/icp.yaml` (set to `false` for strict headcount-verified-only runs).
