# RX — DTR Validation Agent

## Overview
An email-based agent that receives bankruptcy restructuring time entry spreadsheets (DTR files), runs them through a comprehensive validation checklist, and returns a marked-up file with errors + a corrected draft.

## Architecture

```
Email In (review@rx.jean.com or similar)
    │
    ▼
Inbound Email Handler (Postmark / SendGrid Inbound Parse)
    │
    ▼
FastAPI Backend
    ├── Extract .xlsx attachment
    ├── Parse into structured rows
    ├── Run Rules Engine (deterministic checks)
    ├── Run Claude API (judgment checks)
    ├── Generate error report + corrected .xlsx
    │
    ▼
Email Out (send back original w/ comments + corrected draft)
```

## Tech Stack
- **Language**: Python 3.12+
- **Web framework**: FastAPI
- **Email inbound**: Postmark Inbound Webhooks (receives POST with parsed email + attachments)
- **Email outbound**: Postmark or Resend (send results back)
- **LLM**: Claude API (Anthropic Python SDK) — for judgment-based checks
- **Spreadsheet**: openpyxl (read/write .xlsx with comments)
- **Deployment**: Railway or Fly.io (simple, cheap, handles webhooks)
- **Domain/DNS**: Custom domain with MX records pointing to inbound email provider

## Validation Rules (The Checklist)

### Tier 1 — Deterministic (pure code, no LLM needed)

| # | Rule | How to detect |
|---|------|---------------|
| 1 | **No trailing period** | `entry.strip().endswith('.')` |
| 2 | **Hours in 0.1 increments** | `(hours * 10) % 1 != 0` |
| 3 | **Hours > 0** | `hours <= 0` on a substantive entry |
| 4 | **Date falls within week-ending range** | Parse date, check it's ≤ week_ending_date and > week_ending_date - 7 |
| 5 | **Naming convention** | Regex: names in entries must match `[A-Z]\. [A-Z][a-z]+` pattern (e.g., "J. Holloway"), flag "James H." or "Alex F." patterns |
| 6 | **Call participant cross-check** | Group entries by (date, description similarity). All participants on the same call must: (a) have matching hours, (b) have matching descriptions, (c) each have their own row |
| 7 | **Self-inclusion in call entries** | If person X logs a call, X's own name (formatted correctly) must appear in the attendee list |
| 8 | **Missing participant entries** | If a call entry lists names A, B, C — rows for A, B, and C must all exist for that date/description |
| 9 | **Matter code ↔ description consistency** | Build a lookup from the file: each matter code should map to a consistent description. Flag mismatches. |
| 10 | **Inflated hours heuristic** | Flag simple tasks (emails, follow-ups) with hours > threshold (e.g., > 0.5 for emails) |

### Tier 2 — LLM-Assisted (Claude API)

| # | Rule | Why LLM needed |
|---|------|-----------------|
| 11 | **Present tense check** | NLP verb tense detection — "Reviewed" → "Review", "Built out" → "Build out". Could use spaCy but Claude is more accurate for legal language. |
| 12 | **Must start with action verb** | Detect noun-phrase starts like "Outstanding issues list on..." vs. proper "Review outstanding issues..." |
| 13 | **Vagueness detection** | "Work on cash flow" is too vague. Requires judgment about what's specific enough. |
| 14 | **Suggested rewrites** | Generate corrected entry text that fixes all issues while preserving meaning. |
| 15 | **Hours reasonableness** | Does 1.5 hrs for "send follow-up email" make sense? Requires understanding of task complexity. |

## Data Model

```python
@dataclass
class TimeEntry:
    row_number: int
    first_name: str
    last_name: str
    date: date
    week_ending_date: date
    matter_code: str
    matter_description: str
    entry_text: str
    hours: float

@dataclass
class ValidationError:
    row_number: int
    rule_id: int
    severity: str  # "error" | "warning" | "suggestion"
    message: str
    current_value: str
    suggested_fix: str | None

@dataclass
class ValidationReport:
    entries: list[TimeEntry]
    errors: list[ValidationError]
    summary: dict  # counts by severity, rule, person
```

## File Structure

```
rx/
├── CLAUDE_PLAN.md
├── pyproject.toml
├── .env.example          # ANTHROPIC_API_KEY, POSTMARK_TOKEN, etc.
├── src/
│   ├── __init__.py
│   ├── main.py           # FastAPI app, email webhook endpoint
│   ├── parser.py         # Parse .xlsx → list[TimeEntry]
│   ├── rules/
│   │   ├── __init__.py
│   │   ├── base.py       # Rule base class
│   │   ├── formatting.py # Rules 1-3: periods, hour increments, zero hours
│   │   ├── dates.py      # Rule 4: date/week alignment
│   │   ├── names.py      # Rules 5, 7: naming convention, self-inclusion
│   │   ├── calls.py      # Rules 6, 8: cross-entry consistency, missing participants
│   │   ├── matters.py    # Rule 9: matter code consistency
│   │   └── hours.py      # Rule 10: inflated hours heuristic
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── client.py     # Claude API wrapper with structured output
│   │   ├── tense.py      # Rule 11-12: verb tense + action verb check
│   │   ├── vagueness.py  # Rule 13: vagueness detection
│   │   └── rewrite.py    # Rule 14: suggested rewrites
│   ├── report.py         # Generate error report (xlsx with comments + summary sheet)
│   ├── email_handler.py  # Parse inbound email, extract attachment, send response
│   └── output.py         # Generate corrected .xlsx with cell comments
├── tests/
│   ├── test_parser.py
│   ├── test_rules.py
│   ├── test_llm.py
│   └── test_e2e.py       # End-to-end: example file → expected errors
│   └── fixtures/
│       └── example_dtr.xlsx  # The A&M example file
└── scripts/
    └── validate_cli.py   # CLI: python validate_cli.py input.xlsx → output.xlsx
```

## Implementation Phases

### Phase 1 — Core Engine (build first)
1. `parser.py` — parse xlsx into TimeEntry objects
2. All Tier 1 rules (deterministic)
3. `validate_cli.py` — CLI that takes a file, prints errors
4. `output.py` — write errors as cell comments in a new xlsx
5. Tests against the example file (should catch all 20+ errors)

### Phase 2 — LLM Layer
1. Claude API integration with structured output (tool_use)
2. Tense detection + verb check
3. Vagueness detection
4. Auto-rewrite suggestions
5. Batch processing (send multiple entries per API call to reduce cost)

### Phase 3 — Email Interface
1. Set up Postmark inbound webhook
2. `email_handler.py` — receive email, extract xlsx, run validation, email back
3. Response email contains: error summary, original file with comments, corrected draft
4. FastAPI deployment on Railway/Fly.io

### Phase 4 — Polish
1. Web UI (optional) — simple upload page as alternative to email
2. Custom rule configuration per client/firm
3. Historical tracking — learn a firm's matter codes, naming patterns
4. Batch support — multiple files in one email

## What You Need to Set Up

- [ ] **Anthropic API key** — for Claude API (you said you're doing this)
- [ ] **Postmark account** — free tier works to start, for inbound + outbound email
- [ ] **Domain** — for the receiving email address (e.g., review@getrx.com)
- [ ] **Railway or Fly.io account** — for hosting the webhook server
- [ ] **Python 3.12+** — should already be installed

## Cost Estimates

- **Claude API**: ~$0.01-0.05 per file (most checks are deterministic, LLM only for ~5 rules, batched)
- **Postmark**: Free tier = 100 emails/month (plenty for MVP)
- **Railway**: ~$5/month for a small server
- **Domain**: ~$12/year

## Key Design Decisions

1. **Deterministic first, LLM second** — 10 of 15 rules need zero LLM calls. This keeps cost near-zero and latency low.
2. **Email-first UX** — the target users (restructuring analysts) live in email and Excel. No app to install, no login to create.
3. **Comments in cells, not a separate report** — errors should appear exactly where they are in the spreadsheet, as Excel cell comments. This is how reviewers already work.
4. **Corrected draft as second attachment** — always show what you'd change, don't just flag problems.
5. **Conservative by default** — flag as warnings, not auto-correct. Trust is earned over time before enabling auto-fix.
