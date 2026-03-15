# RX — Restructuring Time Entry Review Agent

## What This Does

Bankruptcy restructuring firms (A&M, FTI, Houlihan, etc.) submit thousands of time entries to the court for fee approval. Fee examiners and the US Trustee scrutinize every line. Errors — wrong verb tense, missing periods, inconsistent call logs, inflated hours — lead to fee reductions and look unprofessional.

RX is an AI agent that reviews these time entry spreadsheets and catches errors **before** submission. Upload an Excel file, get back a marked-up version with every error flagged and a corrected draft of each entry.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Streamlit UI                       │
│         Upload .xlsx → View errors → Download        │
└──────────────────────┬──────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────┐
│                 Processing Pipeline                  │
│                                                      │
│  1. Deterministic Checks (pure Python, no LLM)      │
│     - Terminal punctuation                           │
│     - Hours validation (0.1 increments, > 0)         │
│     - Date/week alignment                            │
│     - Naming convention (regex)                      │
│     - Matter code consistency                        │
│     - Vagueness detection (word count)               │
│     - Inflated hours for simple tasks                │
│                                                      │
│  2. LLM Feature Extraction (Claude API, batched)    │
│     - Meeting/call detection                         │
│     - Attendee list parsing                          │
│     - Verb tense analysis                            │
│     - Noun phrase vs. verb start detection            │
│                                                      │
│  3. Cross-Referencing Engine (pure Python)           │
│     - Call participant hour matching                  │
│     - Missing participant entries                     │
│     - Self-inclusion in attendee lists               │
│                                                      │
│  4. LLM Correction Generation (Claude API, batched) │
│     - Rewrites entries fixing all identified errors  │
│     - Preserves original meaning                     │
│     - Produces error summary per entry               │
└─────────────────────────────────────────────────────┘
```

## Code Structure

```
rx/
├── app.py                  # Streamlit web UI
├── core/
│   ├── pipeline.py         # Orchestrates the 4-stage pipeline
│   ├── deterministic.py    # 8 rules, zero LLM calls
│   ├── llm_extraction.py   # Claude API — batched feature extraction
│   ├── cross_referencing.py# Meeting consistency checks
│   └── correction.py       # Claude API — batched entry rewrites
├── requirements.txt
└── .env                    # ANTHROPIC_API_KEY
```

## Key Design Decisions

- **Deterministic first**: 8 of 13 checks are pure code — fast, free, 100% reliable
- **Claude for judgment calls**: Verb tense, vagueness, and rewrites use the LLM
- **Batched API calls**: 8-10 entries per Claude call to minimize cost and latency
- **Structured output via tool_use**: Claude returns JSON, not free text — no parsing needed
- **Conservative**: Flags and suggests, doesn't auto-correct. Trust comes first.

## Setup

```bash
pip install -r requirements.txt
# Add your Anthropic API key to .env
streamlit run app.py
```
