# PakkaREG — Deterministic GST Registration (Form GST REG-01) Rules Engine (PoC)

**Team Nexura** · EY Techathon 7.0 · **Problem Statement 3 (Challenge III: AI for every business)**

**Live Interactive Browser Demo:** https://archi1210-b.github.io/EY_Techathon_pakka_rules/

> **Authority Notice:** PakkaREG is a voice-first regulatory-readiness navigator and pre-filing guard. It **never** files live applications on `gst.gov.in`, never provides legal certification, and never claims an official registration approval.

---

## Why This Repo Exists (Round-1 Proof of Concept)

In India, **40–50%** of fresh Form GST REG-01 applications face officer clarification queries (**Form GST REG-03**, Rule 9(2))—mostly due to broken premises ownership chains (missing NOC / landlord proof) and address mismatches—while generic LLMs routinely hallucinate state thresholds or miss recent CBIC amendments.

For Round 1, we built and verified the **deterministic legal core** (`CGST-REG01-v2026.1`) up front, keeping statutory rules strictly separate from LLM extraction and explanations:

- **12 versioned CGST rules** covering current 2025–2026 provisions:
  - **R-01:** Turnover thresholds (₹40L goods / ₹20L services or mixed / ₹10L special states) + all **10 states/UTs excluded from the ₹40L limit** under Notification 10/2019-CT + excluded goods.
  - **R-02 & R-03:** Compulsory inter-state supply (`s.24(i)`) and intra-state e-commerce goods Enrolment ID exemption (`s.24(ix)` r/w **Notification 34/2023-CT**).
  - **R-04:** **Rule 14A Simplified 3-Day Fast-Track Scheme** (**Notification 18/2025-CT**, effective Nov 1, 2025 — monthly B2B output tax ≤ ₹2.5L + Aadhaar authentication).
  - **R-05 & R-06:** Composition eligibility (`s.10`) and 30-day filing window (`s.25(1)`).
  - **R-07 / R-08:** **Premises Chain-of-Custody Verifier & CBIC Instr. 03/2025-GST Guard** (utility bill freshness ≤ 2 months, owned/rented/family-consent NOC links, token-level REG-01 address drift detection, and explicit over-collection protection under **CBIC Instruction No. 03/2025-GST, Apr 17, 2025**).
  - **R-09 & R-10:** Verification track predictor (OTP vs **Rule 8(4A)** Biometric GSK vs **Rule 25** opt-out physical visit) + **Rule 10A** 30-day post-grant bank auto-suspension warning.
  - **R-11 & R-12:** Ambiguous supply / PAN–Aadhaar mismatch human escalation + hard code-enforced refusal of live filing, back-dating, or turnover-splitting evasion.
- **Counterfactual Pathway Diff (`diff_decisions`)** & **Trigger Proximity Radar** (flags when adding ₹1 of paid services halves the threshold from ₹40L to ₹20L).
- **SHA-256 Audit Hash** attached to every Decision Pack.

---

## Quick Run (Python 3.9+, Zero External Dependencies)

### 1. Run the live `v1 -> v2 -> v3` demo trace (Sunita's Achaar Ghar, Indore)
```bash
python pakka_rules.py
```

### 2. Run the 25-case deterministic verification suite
```bash
python -m unittest test_pakka_rules.py -v
```

**Expected output:** `Ran 25 tests in ~0.004s ... OK`

| Verification Category | Cases | Status |
| :--- | :---: | :---: |
| Thresholds & 10 Excluded States / Excluded Goods | 5 | 5 / 5 PASS |
| Inter-State, ECO (Notif. 34/2023-CT) & Rule 14A (Nov 2025) | 6 | 6 / 6 PASS |
| Premises Chain-of-Custody, Stale Bills & Address Drift | 5 | 5 / 5 PASS |
| Missing Facts, Ambiguity, GSK/Rule 25 Track & Escalation | 5 | 5 / 5 PASS |
| Authority Refusals, Proximity Cliff & Rule 10A Guard | 4 | 4 / 4 PASS |

---

## Files

- `index.html` — Live interactive single-file web simulator (voice/Hinglish Read-Back Gate, Counterfactual Pathway Diff, Chain-of-Custody verifier, printable Draft NOC, Mock REG-01, and in-browser 25/25 test suite).
- `pakka_rules.py` — Deterministic Python rules engine, Premises Chain-of-Custody verifier, Counterfactual Pathway Diff, and audit-hash generator.
- `test_pakka_rules.py` — 25 unit tests covering all 5 mandated PS3 stress scenarios and 20 Indian GST edge cases.

## Official Grounding Sources
CGST Act 2017 (`s.2(6), 7, 10, 22, 24, 25`) · CGST Rules 2017 (`Rules 8, 8(4A), 9, 10A, 14A, 25`) · **CBIC Instruction No. 03/2025-GST (17 Apr 2025)** · CBIC Notifications `10/2019-CT`, `03/2022-CT`, `34/2023-CT`, `18/2025-CT` · `gst.gov.in` REG-01 Manual.
