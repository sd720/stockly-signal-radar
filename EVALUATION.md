# Stockly Signal Radar — Evaluation Report

## 1. Benchmark Methodology
We hand-labeled **48 documents** across three source types (`job_posting`, `sec_filing`, `news`) in [`data/eval/labeled_documents.json`](data/eval/labeled_documents.json):
- **35 positive documents** covering all 15 Stockly buying signals across both **direct** (explicit) and **indirect** (implied workflow pain) mentions.
- **13 negative documents** designed to test false-positive resistance and ICP gating:
  - Routine manufacturing jobs with no buying signal (CNC Machinist, HR Generalist, Maintenance Tech, QA Inspector, Forklift Operator, standard SAP BOM Production Planner)
  - Non-manufacturing companies using misleading buzzwords (B2B SaaS running an engineering `"Kanban board"` in Jira + `"corporate AI initiative"`, Acute-care hospital with `"shortages"` of nursing staff, Retail grocery replenishment, FinTech)
  - Non-US manufacturing postings (Munich, Germany)
  - Unresolved staffing agency postings (`Aerotek`, `Peak Performance Staffing`)

Each document passes through the exact production pipeline:
1. Staffing agency filter + company resolution
2. ICP gate (US geography, NAICS 31–33 / SIC 2000–3999 / manufacturing context, 50–5,000 headcount)
3. Direct regex pass + Indirect semantic classifier + strict verbatim quote verification (`"No quote, no signal"`)

## 2. Quantitative Results (Direct vs. Indirect)
Measured by running `python scripts/evaluate.py` (with offline `all-MiniLM-L6-v2` semantic embeddings active):

| Segment | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| **Direct Matches** | 25 | 0 | 1 | **100.0%** | **96.2%** | **98.0%** |
| **Indirect Matches** | 29 | 5 | 2 | **85.3%** | **93.5%** | **89.2%** |
| **Overall** | 54 | 5 | 3 | **91.5%** | **94.7%** | **93.1%** |

- **Negative Document Clean Pass Rate:** **13 / 13 (100.0%)** — zero false positives from non-manufacturing buzzwords, unresolved staffing agencies, non-US companies, or routine manufacturing postings.
- **Quote Grounding Verification:** 100% of reported signals contain exact word-for-word substrings from the source document.

## 3. Honest Failure Analysis (Real Errors Observed)

### Failure Case 1: Co-occurring Clause Spillover (`eval_12` — Atlas Sheet Metal)
- **Source Text:** *"Responsibilities include expediting critical materials and placing emergency spot buys to prevent line stops when vendor deliveries slip."*
- **Expected:** `emergency_purchases_expediting` (direct)
- **Predicted:** `emergency_purchases_expediting` (direct) **+** `material_shortages_disrupt_production` (indirect — **False Positive**)
- **Why it got it wrong:** Our indirect rule for `material_shortages_disrupt_production` looks for `"line stop"` co-occurring with `"material"` or `"component"` inside the same sentence. Because the sentence mentions `"expediting critical materials ... to prevent line stops"`, the rule treated the preventive rationale as active production disruption.
- **Mitigation:** Exclude hypothetical/preventive modal framing (`"to prevent line stops"`, `"avoid future shortages"`) unless accompanied by active shortage evidence, or prefer the LLM classifier when available to distinguish preventive intent from current operational pain.

### Failure Case 2: Direct-vs-Indirect Boundary Ambiguity (`eval_21` — Delta Automation Group)
- **Source Text:** *"Investigate supplier delays and their impact on orders while maintaining and updating safety stock and lead times in the ERP monthly."*
- **Expected:** `safety_stock_and_lead_times_reviewed_periodically` (**direct**)
- **Predicted:** `safety_stock_and_lead_times_reviewed_periodically` (**indirect**) — counted as 1 direct FN and 1 indirect FP under strict `(signal_id, match_type)` scoring.
- **Why it got it wrong:** Notice the word `"monthly"` appeared at the very end of the sentence after `"in the ERP"`, whereas our direct regex expected `"monthly"` immediately after `"safety stock and lead times"` or `"in the ERP"`. As a result, the direct regex missed it and the indirect classifier picked up `"maintain/update safety stock ... in ERP"`.
- **Mitigation:** Broaden direct regex distance between parameter nouns and cadence adverbs (`periodically|monthly|quarterly`) inside the same clause, while noting that in production both still identify the right company and signal.

### Failure Case 3: Semantic Overlap on Paraphrased Supplier Workflows (`eval_32` & `eval_34`)
- **Source Text (`eval_32` — Sovereign Defense Mfg):** *"When suppliers push out dock dates, our planners currently have to dig through email chains and manually trace which downstream shop orders are exposed, while keeping emergency air cargo on standby for late fasteners."*
- **Expected (`eval_32`):** `supplier_delays_require_manual_investigation` (indirect) + `emergency_purchases_expediting` (indirect)
- **Predicted (`eval_32`):** `supplier_delays_require_manual_investigation` (indirect — **caught by `all-MiniLM-L6-v2` embeddings!**) + `confirmed_dates_differ_from_requested_dates` (indirect FP); missed `emergency_purchases_expediting` (indirect FN).
- **Source Text (`eval_34` — Valence Motion Systems):** *"Continuously update ERP delivery dates based on vendor acknowledgement exceptions and audit supplier order confirmations against MRP due dates."* -> `confirmed_dates_differ_from_requested_dates` (TP) + `supplier_delays_require_manual_investigation` (indirect FP).
- **Why it got it wrong:** Adding `all-MiniLM-L6-v2` embeddings raised indirect recall to **93.5%** (catching `eval_32`'s paraphrased order-impact investigation without exact keywords), at the cost of occasional semantic spillover between closely related supplier-tracking concepts (`confirmed_dates_differ...` vs `supplier_delays_require_manual_investigation`).
- **Mitigation:** Tune per-signal embedding similarity thresholds or enable an external LLM classifier (`OPENAI_API_KEY` / `GEMINI_API_KEY`) for final disambiguation while keeping verbatim quote verification.

### Failure Case 4: Negation Awareness & Colloquial Phrasing (`eval_47` — Vector CNC Systems)
- **Source Text:** *"Note: we are migrating to Epicor next quarter and currently keep safety buffers flat year-round rather than reviewing them, while our planners still juggle a daily morning parts crunch before the floor shift starts."*
- **Expected:** `erp_modernization` (direct) + `manual_daily_shortage_reports` (indirect)
- **Predicted:** `erp_modernization` (direct) only; missed `manual_daily_shortage_reports` (**False Negative**).
- **Why it got it wrong (and what worked):** Our pipeline correctly resisted the negated phrase `"keep safety buffers flat year-round rather than reviewing them"` (no false positive on safety stock review!), but missed `"daily morning parts crunch"` because `"crunch"` wasn't in our local `"hot list / clear-to-build / short parts"` vocabulary.
- **Mitigation:** Enable the LLM indirect classifier for nuanced colloquial descriptions (`"morning parts crunch"`) and add negation-window checks around direct/indirect matches.
