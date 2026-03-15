import pandas as pd
from dotenv import load_dotenv
import anthropic

load_dotenv()
client = anthropic.Anthropic()

CORRECTION_TOOL = {
    "name": "record_corrections",
    "description": "Record the corrected entries for a batch of time entries.",
    "input_schema": {
        "type": "object",
        "properties": {
            "corrections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "suggested_entry": {"type": "string", "description": "Corrected time entry text. Active present tense, no terminal punctuation, proper name format."},
                        "error_summary": {"type": "string", "description": "Concise summary of fixes applied, or '✓ CORRECT' if no fixes needed."}
                    },
                    "required": ["index", "suggested_entry", "error_summary"]
                }
            }
        },
        "required": ["corrections"]
    }
}

BATCH_SIZE = 8


def generate_corrections_batch(entries: list[dict]) -> list[dict]:
    """
    Send a batch of entries with their errors to Claude for correction.
    """
    if not entries:
        return []

    entries_text = "\n\n".join(
        f"[{e['index']}] Original: \"{e['text']}\"\nHours: {e['hours']}\nErrors:\n" +
        "\n".join(f"  - {err}" for err in e['errors'])
        for e in entries
    )

    try:
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            tools=[CORRECTION_TOOL],
            tool_choice={"type": "tool", "name": "record_corrections"},
            messages=[
                {
                    "role": "user",
                    "content": f"""You are a restructuring billing review agent. For each entry below, rewrite it to fix the identified errors.

Rules:
- Must begin with an active present-tense verb (e.g., "Review", "Prepare", "Participate")
- No terminal punctuation (no periods at the end)
- Names must use "First Initial. Last Name" format (e.g., "J. Holloway", not "James H.")
- All call/meeting participants should be listed including the author
- Be specific about work performed (no vague entries like "Work on cash flow")
- Preserve the original meaning and substance

If an entry has no errors, return it unchanged with '✓ CORRECT' as the error_summary.

Entries to correct:
{entries_text}"""
                }
            ],
        )

        for block in response.content:
            if block.type == "tool_use":
                return block.input.get("corrections", [])

        return []
    except Exception as e:
        print(f"Error generating corrections: {e}")
        return []


def run_corrections(df: pd.DataFrame, batch_progress_callback=None) -> pd.DataFrame:
    """
    Runs correction generation over the dataframe in batches using Claude.
    """
    df_out = df.copy()

    if "Suggested Entry" not in df_out.columns:
        df_out["Suggested Entry"] = ""
    if "Error Flag / Notes" not in df_out.columns:
        df_out["Error Flag / Notes"] = ""

    # Build entries list with all accumulated errors
    all_entries = []
    for index, row in df_out.iterrows():
        original_entry = str(row.get("Time Entry", "")).strip()
        hours = row.get("Hours", 0)

        all_errors = []

        if isinstance(row.get("Deterministic_Errors"), list):
            all_errors.extend(row["Deterministic_Errors"])

        if isinstance(row.get("Cross_Ref_Errors"), list):
            all_errors.extend(row["Cross_Ref_Errors"])

        # Add grammar flags from LLM extraction
        if not row.get("is_active_present_tense") and row.get("begins_with_verb") is not None:
            if not row.get("is_active_present_tense"):
                all_errors.append("Entry does not begin with an active present-tense verb")
        if row.get("begins_with_verb") is False:
            all_errors.append("Entry begins with a noun phrase rather than a verb")

        if not all_errors:
            # No errors — mark as correct without LLM call
            df_out.at[index, "Suggested Entry"] = original_entry
            df_out.at[index, "Error Flag / Notes"] = "✓ CORRECT"
            continue

        all_entries.append({
            "index": index,
            "text": original_entry,
            "hours": hours,
            "errors": all_errors
        })

    total = len(all_entries)
    processed = 0

    # Process in batches
    for i in range(0, total, BATCH_SIZE):
        batch = all_entries[i:i + BATCH_SIZE]
        results = generate_corrections_batch(batch)

        for r in results:
            idx = r.get("index")
            if idx is not None and idx in df_out.index:
                df_out.at[idx, "Suggested Entry"] = r.get("suggested_entry", "")
                df_out.at[idx, "Error Flag / Notes"] = r.get("error_summary", "")

        processed += len(batch)
        if batch_progress_callback:
            batch_progress_callback(processed, total)

    # Fill any remaining unprocessed rows
    for index, row in df_out.iterrows():
        if df_out.at[index, "Error Flag / Notes"] == "":
            df_out.at[index, "Suggested Entry"] = str(row.get("Time Entry", ""))
            df_out.at[index, "Error Flag / Notes"] = "✓ CORRECT"

    return df_out
