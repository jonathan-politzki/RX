# RX — Restructuring Billing Review Agent

## The Problem

Bankruptcy restructuring firms (A&M, FTI, Houlihan, etc.) submit thousands of time entries to the court as part of fee applications. The US Trustee and court-appointed fee examiners review every line. Errors — wrong verb tense, missing periods, inconsistent meeting logs, inflated hours, wrong matter codes — lead to fee reductions and reputational damage. Currently, junior analysts spend days manually reviewing these entries against a checklist before submission.

## What RX Does

Upload an Excel DTR file. RX runs every entry through a 3-stage validation pipeline and returns a corrected file with every error flagged and a suggested fix for each one.

## Who It's For

- **Primary buyer**: Restructuring advisory firms (the ones submitting fee applications)
- **Secondary buyer**: Fee examiners (the ones reviewing them — Legal Decoder already plays here)

## Market Gap

Legal Decoder serves fee examiners (post-submission review). Nobody is selling pre-submission QA to the advisory firms themselves. General legal billing tools (Clio, Bill4Time) track time but don't validate entry content.

---

## Architecture

```
Upload .xlsx
    │
    ▼
┌──────────────────────────────────────────────┐
│  Stage 1: Deterministic Checks               │
│  Pure Python, zero LLM cost, instant         │
│                                              │
│  • Terminal punctuation (no periods)          │
│  • Hours in 0.1 increments, hours > 0        │
│  • Date within week-ending range             │
│  • Naming convention regex                   │
│  • Matter code ↔ description consistency     │
│  • Vagueness heuristic (word count)          │
│  • Inflated hours for simple tasks           │
│  • Missing required fields                   │
└──────────────────┬───────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────┐
│  Stage 2: Claude AI Review                   │
│  Single smart pass, batched (15 entries/call)│
│                                              │
│  Receives: full file context, employee       │
│  roster, deterministic flags already found   │
│                                              │
│  Catches:                                    │
│  • Past tense → present tense               │
│  • Noun phrase starts (no leading verb)      │
│  • Vague descriptions (contextual)           │
│  • Hours unreasonable for described work     │
│  • Matter code vs. actual work mismatch      │
│  • Meeting detection + attendee parsing      │
│                                              │
│  Outputs: errors + corrected entry text      │
└──────────────────┬───────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────┐
│  Stage 3: Cross-Referencing                  │
│  Pure Python, uses Stage 2 meeting data      │
│                                              │
│  • Meeting hours match across participants   │
│  • All listed attendees have their own entry │
│  • Authors include themselves in attendee    │
│    list                                      │
└──────────────────┬───────────────────────────┘
                   │
                   ▼
  Compiled output: Error Flag / Notes +
  Suggested Entry for every row
    │
    ▼
  Streamlit UI: review table + .xlsx download
```

---

## Code

```
rx/
├── app.py                     Streamlit UI — upload, run, review, download
├── core/
│   ├── pipeline.py            Orchestrates 3 stages, progress callbacks
│   ├── deterministic.py       8 rules, pure Python, no API calls
│   ├── llm_review.py          Claude API — single smart review pass
│   │                          (system prompt as senior billing analyst,
│   │                           structured output via tool_use,
│   │                           batches of 15 entries per call)
│   ├── cross_referencing.py   Meeting consistency checks — groups by
│   │                          date/matter/attendees, checks hours +
│   │                          missing participants + self-inclusion
│   └── __init__.py
├── requirements.txt           streamlit, pandas, openpyxl, anthropic, pydantic
├── .env                       ANTHROPIC_API_KEY
└── CLAUDE_PLAN.md             Full roadmap (email interface, deployment, etc.)
```

### Key file details

**`core/deterministic.py`** — 8 checks that need zero intelligence:
1. Missing required fields
2. Terminal punctuation
3. Hours > 0 and in 0.1 increments
4. Date within week-ending window
5. Naming convention (regex catches "James H." pattern)
6. Matter code ↔ description consistency (flags outliers only)
7. Vagueness (entries ≤ 4 words)
8. Hours too high for email-type tasks

**`core/llm_review.py`** — One Claude call per batch of 15 entries. The system prompt tells Claude to act as a senior restructuring billing analyst. It receives the employee roster, all entries with their deterministic flags, and returns structured JSON via tool_use: `{row, is_meeting, attendees, llm_errors, suggested_entry}` for each entry.

**`core/cross_referencing.py`** — Groups meeting entries by (date, matter code, attendee list). For each group, checks: do all participants log the same hours? Did every listed attendee file their own entry? Did the author include themselves?

**`core/pipeline.py`** — Runs stages 1→2→3, merges all errors (deterministic + LLM + cross-ref) into deduplicated `Error Flag / Notes` column, ensures every row has a `Suggested Entry`.

---

## Roadmap

Current state: **Streamlit web UI, works end-to-end on example file.**

Next:
1. **Email interface** — send DTR to review@domain.com, get back audited file (Postmark inbound webhooks + FastAPI)
2. **Excel cell comments** — errors appear as comments on the actual cells, not just a column
3. **Firm-specific rules** — configurable matter code lists, custom naming conventions
4. **Historical learning** — track patterns per firm over time

---

## Cost to Run

- **Claude API**: ~$0.01–0.05 per file (most checks are deterministic; LLM only called 2-3 times for a 30-row file)
- **Hosting**: ~$5/mo on Railway or Fly.io
- **Domain**: ~$12/yr
