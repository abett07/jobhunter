# JobHunter AI v3 — Gap Analysis, Bugs/Flaws, and Stabilization Plan

## Current vibe-coded state (quick truth)

The app has a strong prototype structure (modular crawler/scorer/apply/tracker flow), but it is **not yet production-safe autonomous job apply AI**.

It currently behaves like:
- a best-effort scraper,
- a heuristic scorer,
- a fragile browser form filler,
- and an Excel tracker.

It does **not** yet guarantee correct end-to-end applications across major boards, and it has no robust control plane, rollback, or compliance guardrails.

---

## Critical gaps (what blocks “actually works”)

## 1) Reliability gap (high)
- Board scraping is brittle and dependent on changing HTML selectors + anti-bot behavior.
- No retry budget policy, circuit breakers, or health states per board.
- No queue-based execution model (single process, no durable jobs).

### Consequence
The same config can succeed one day and fail the next with no deterministic fallback.

## 2) Automation safety gap (high)
- Generic “Apply/Submit” selector clicking can trigger unintended actions.
- No mandatory human approval checkpoint in live mode before final submit.
- No structured per-site state machine (e.g., LinkedIn Easy Apply vs external ATS flows).

### Consequence
False submissions, incomplete applications, or accidental clicks.

## 3) Data quality gap (high)
- Resume tailoring and application Q&A are unconstrained text generation.
- No answer verifier for legally sensitive fields (work authorization, sponsorship, relocation, salary, veteran/disability/EEO).
- No schema-level validation on generated answers.

### Consequence
Inconsistent or risky answers across forms.

## 4) Recruiter outreach gap (high)
- Email discovery is mostly guessed patterns + weak validation.
- No real verification API, domain confidence score, or bounce handling.
- No legal/compliance throttle by domain/company policy.

### Consequence
Low deliverability + potential reputation risk on sender account.

## 5) Tracking/observability gap (medium-high)
- Excel tracker exists, but no canonical event log model.
- No idempotency keys across search/apply/email phases.
- No SLA metrics dashboard (success rate by board, parse failures, submit failures, CAPTCHA rate).

### Consequence
Hard to debug and impossible to trust at scale.

## 6) F1 STEM OPT policy gap (medium-high)
- Keyword filters exist, but not a formal policy engine.
- “USA-only” and “no clearance/citizenship/GC-only” should be rule-based with explainable reject reasons.
- No enforcement for “unknown sponsorship status” handling strategy.

### Consequence
Potentially wasted applications on ineligible roles.

---

## Bugs/flaws to address immediately (P0/P1)

## P0 (do first)
1. Add **pre-submit guardrail**: in `--live`, require explicit confirmation when confidence < threshold or unknown legal fields exist.
2. Add **deterministic field policy** for auth/sponsorship/citizenship/clearance answers (never free-generate these).
3. Add **board adapters** with strict per-board submit flow (no generic submit fallback unless adapter approves).
4. Add **idempotency key** (`job_id + profile_hash + date`) to prevent duplicate apply/email actions.

## P1
5. Add per-board retry/backoff + error taxonomy (`blocked`, `captcha`, `selector_miss`, `network`, `validation_fail`).
6. Add confidence-scored recruiter email verification integration.
7. Add structured run report JSON (for every pipeline run).

---

## What to build so it becomes a true “job application AI agent”

## Target architecture
- **Ingestion layer:** official APIs first, scraping second.
- **Normalization layer:** unified `JobPosting` schema + strict validators.
- **Eligibility policy engine:** rule set for OPT/USA constraints.
- **Decision engine:** ranking + explainability (`why matched`, `why rejected`).
- **Application execution layer:** per-board ATS adapters with deterministic form maps.
- **Outreach layer:** recruiter discovery + verification + templated mailing.
- **Tracking layer:** append-only event log + Excel/Sheets export sync.
- **Ops layer:** monitoring, failure alerts, run replay, and kill switch.

---

## OPT-specific rules you should enforce (USA, no clearance/GC/citizens-only)

Implement a dedicated policy file (YAML/JSON rules):

- Allow locations: `United States`, US states, and `Remote (US)` only.
- Hard reject on text patterns:
  - `US citizen only`, `citizenship required`, `green card required`, `permanent resident only`,
  - `clearance required`, `TS/SCI`, `public trust`, `ITAR`, `U.S. person`, `export control`.
- Soft reject or manual review:
  - unknown work authorization section,
  - ambiguous sponsorship language.
- Always answer legal fields from **fixed profile policy map**, not LLM free text.

---

## 30-day stabilization plan

## Week 1 — Safety + correctness
- Add submit guardrail + mandatory dry-run evidence bundle (screenshots + extracted answers).
- Build legal-field deterministic answer map.
- Add pipeline run JSON report and failure taxonomy.

## Week 2 — Board robustness
- Build adapters for top 2 targets first (LinkedIn Easy Apply + one ATS).
- Add retries/backoff + selector contract tests.
- Add CAPTCHA detection and graceful skip.

## Week 3 — Outreach + tracking
- Add recruiter email verification provider.
- Add dedupe keys across apply and email.
- Add Google Sheets export (in addition to Excel).

## Week 4 — Quality hardening
- Add integration test harness with saved HTML fixtures.
- Add policy unit tests for OPT eligibility engine.
- Define SLOs (apply success rate, false-submit rate, duplicate rate).

---

## Definition of “actually works” (acceptance criteria)

- 95%+ runs complete without unhandled exceptions.
- <1% duplicate applications.
- 0 unauthorized submissions (every live submit has evidence + policy pass).
- 100% legal/auth fields answered from deterministic policy map.
- All rejected jobs include machine-readable reason codes.
- Daily tracker sync to Excel + optional Google Sheets.

---

## Implementation priorities summary

1. **Safety controls first** (submit gate, legal answer policy).
2. **Board-specific adapters** next (remove generic brittle flow).
3. **Observability and idempotency** for trust.
4. **Recruiter verification + outreach hygiene** for real outcomes.
5. **OPT policy engine** to stay aligned with your constraints.

