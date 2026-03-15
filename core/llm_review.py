"""
Single intelligent LLM review pass.

Instead of mechanically extracting features and then separately generating corrections,
this sends the ENTIRE file context to Claude and asks it to review like an experienced
restructuring billing analyst would — catching things rules can't.
"""

import pandas as pd
import json
from dotenv import load_dotenv
import anthropic

load_dotenv()
client = anthropic.Anthropic()

REVIEW_TOOL = {
    "name": "record_review",
    "description": "Record the review results for a batch of time entries.",
    "input_schema": {
        "type": "object",
        "properties": {
            "reviews": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "row": {"type": "integer", "description": "Row number from the input"},
                        "is_meeting": {"type": "boolean", "description": "Whether this entry describes a call/meeting/conference"},
                        "attendees": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "All attendees in 'F. LastName' format, including the author"
                        },
                        "llm_errors": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Issues found that require judgment (tense, vagueness, reasonableness, context problems)"
                        },
                        "suggested_entry": {
                            "type": "string",
                            "description": "Corrected entry text, or the original if no changes needed"
                        },
                    },
                    "required": ["row", "is_meeting", "attendees", "llm_errors", "suggested_entry"]
                }
            }
        },
        "required": ["reviews"]
    }
}

SYSTEM_PROMPT = """You are a senior restructuring billing review analyst. You've reviewed thousands of fee applications for bankruptcy cases and know exactly what the US Trustee and fee examiners look for.

You are reviewing Daily Time Record (DTR) entries before they are submitted to the court. Your job is to catch problems that automated rules can't — things that require understanding context, intent, and professional standards.

BILLING GUIDELINES you enforce:
1. VERB TENSE: Entries MUST begin with an active present-tense verb (e.g., "Review", "Prepare", "Participate", "Draft", "Analyze"). Flag past tense ("Reviewed", "Prepared", "Built out") and noun phrases ("Outstanding issues list...").
2. SPECIFICITY: Entries must describe what was actually done. "Work on cash flow" is unacceptable. "Update 13-week cash flow model with week 3 actuals and reforecast disbursements" is good.
3. NAMES: All people referenced must use "F. LastName" format (e.g., "J. Holloway"). Flag "James H.", "James Holloway" (full name in entry), or any other format.
4. HOURS REASONABLENESS: Flag hours that don't match the complexity of the described work. A follow-up email is 0.1-0.2 hrs. A detailed memo review is 1-3 hrs. Use your judgment.
5. MEETINGS: All participants on the same call should have consistent descriptions and hours. Each participant should list all attendees including themselves.
6. MATTER CODES: If the described work doesn't match the matter category, flag it.

When you find issues, be specific about WHAT is wrong and WHY. Don't just say "past tense" — say "starts with 'Reviewed' (past tense); should be 'Review and reconcile...'"

When suggesting corrections, preserve the original meaning and substance. Just fix the form."""

BATCH_SIZE = 15  # Claude can handle more context than extraction-only calls


def _format_entries_for_review(rows: list[dict]) -> str:
    """Format a batch of entries as a readable table for Claude."""
    lines = []
    for r in rows:
        lines.append(
            f"[Row {r['row']}] {r['author']} | {r['date']} | {r['matter_code']} {r['matter_desc']} | "
            f"{r['hours']} hrs | \"{r['text']}\""
        )
        if r['det_errors']:
            lines.append(f"  ^ Automated flags: {'; '.join(r['det_errors'])}")
    return "\n".join(lines)


def _build_roster(df: pd.DataFrame) -> str:
    """Build a roster of all employees in the file for Claude's reference."""
    employees = set()
    for _, row in df.iterrows():
        fn = str(row.get("First Name", "")).strip()
        ln = str(row.get("Last Name", "")).strip()
        if fn and ln and fn != "nan":
            employees.add(f"{fn[0]}. {ln} ({fn} {ln})")
    return ", ".join(sorted(employees))


def run_llm_review(df: pd.DataFrame, batch_progress_callback=None) -> pd.DataFrame:
    """
    Single intelligent review pass over the dataframe.
    Sends entries in batches with full file context.
    Returns df with: is_meeting, attendees, LLM_Errors, Suggested Entry columns.
    """
    df_out = df.copy()

    # Initialize columns
    for col in ["is_meeting", "LLM_Errors", "Suggested Entry"]:
        if col not in df_out.columns:
            df_out[col] = "" if col != "is_meeting" else False
    if "attendees" not in df_out.columns:
        df_out["attendees"] = [[] for _ in range(len(df_out))]
    if "LLM_Errors" not in df_out.columns:
        df_out["LLM_Errors"] = [[] for _ in range(len(df_out))]

    roster = _build_roster(df_out)

    # Build all entries
    all_entries = []
    for index, row in df_out.iterrows():
        entry_text = str(row.get("Time Entry", "")).strip()
        if not entry_text or entry_text == "nan":
            continue

        fn = str(row.get("First Name", "")).strip()
        ln = str(row.get("Last Name", "")).strip()
        date_val = row.get("Date")
        try:
            date_str = pd.to_datetime(date_val).strftime("%m/%d/%y") if pd.notna(date_val) else "?"
        except Exception:
            date_str = str(date_val)

        det_errors = row.get("Deterministic_Errors", [])
        if not isinstance(det_errors, list):
            det_errors = []

        all_entries.append({
            "index": index,
            "row": index + 2,  # Excel row (1-indexed + header)
            "author": f"{fn} {ln}",
            "date": date_str,
            "matter_code": str(row.get("Matter Code", "")),
            "matter_desc": str(row.get("Matter Description", "")),
            "hours": row.get("Hours", 0),
            "text": entry_text,
            "det_errors": det_errors
        })

    total = len(all_entries)
    processed = 0

    for i in range(0, total, BATCH_SIZE):
        batch = all_entries[i:i + BATCH_SIZE]
        entries_text = _format_entries_for_review(batch)

        try:
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=8192,
                system=SYSTEM_PROMPT,
                tools=[REVIEW_TOOL],
                tool_choice={"type": "tool", "name": "record_review"},
                messages=[
                    {
                        "role": "user",
                        "content": f"""Review these DTR entries. The team roster is: {roster}

Some entries already have automated flags noted below them — incorporate those into your review but also look for issues the rules missed.

Focus on: verb tense, vagueness, hours reasonableness, name formatting in entry text, and whether the described work matches the matter code/description. For meetings, identify all attendees.

{entries_text}"""
                    }
                ],
            )

            # Extract results
            results = []
            for block in response.content:
                if block.type == "tool_use":
                    results = block.input.get("reviews", [])

            # Map back to dataframe
            row_to_idx = {e["row"]: e["index"] for e in batch}
            for r in results:
                row_num = r.get("row")
                idx = row_to_idx.get(row_num)
                if idx is not None and idx in df_out.index:
                    df_out.at[idx, "is_meeting"] = r.get("is_meeting", False)
                    df_out.at[idx, "attendees"] = r.get("attendees", [])
                    df_out.at[idx, "LLM_Errors"] = r.get("llm_errors", [])
                    df_out.at[idx, "Suggested Entry"] = r.get("suggested_entry", "")

        except Exception as e:
            print(f"Error in LLM review batch: {e}")
            # On failure, keep original entries
            for entry in batch:
                idx = entry["index"]
                df_out.at[idx, "Suggested Entry"] = entry["text"]
                df_out.at[idx, "LLM_Errors"] = []

        processed += len(batch)
        if batch_progress_callback:
            batch_progress_callback(processed, total)

    return df_out
