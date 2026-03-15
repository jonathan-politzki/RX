import os
import json
import pandas as pd
from dotenv import load_dotenv
import anthropic

load_dotenv()

client = anthropic.Anthropic()

EXTRACTION_TOOL = {
    "name": "record_extraction",
    "description": "Record the extracted features from a batch of time entries.",
    "input_schema": {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer", "description": "The entry index number"},
                        "is_meeting": {"type": "boolean", "description": "True if entry describes a meeting, call, or conference"},
                        "attendees": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Attendees in 'F. LastName' format. Include the author if they participated."
                        },
                        "is_active_present_tense": {"type": "boolean", "description": "True if entry begins with active present-tense verb (e.g., 'Review', 'Draft'). False for past tense ('Reviewed') or noun phrases."},
                        "begins_with_verb": {"type": "boolean", "description": "True if entry begins with any verb. False if starts with noun phrase."},
                    },
                    "required": ["index", "is_meeting", "attendees", "is_active_present_tense", "begins_with_verb"]
                }
            }
        },
        "required": ["results"]
    }
}

BATCH_SIZE = 10


def extract_features_batch(entries: list[dict]) -> list[dict]:
    """
    Send a batch of entries to Claude and get structured extraction for all of them.
    """
    if not entries:
        return []

    entries_text = "\n".join(
        f"[{e['index']}] Author: {e['author']} | Entry: {e['text']}"
        for e in entries
    )

    try:
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            tools=[EXTRACTION_TOOL],
            tool_choice={"type": "tool", "name": "record_extraction"},
            messages=[
                {
                    "role": "user",
                    "content": f"""Analyze each time entry below. For each, determine:
1. Is it a meeting/call/conference?
2. List all attendees mentioned (use "F. LastName" format, e.g., "J. Holloway"). Include the author as an attendee if they participated.
3. Does it begin with an active present-tense verb? (e.g., "Review" yes, "Reviewed" no, "Outstanding issues..." no)
4. Does it begin with any verb at all? (vs. a noun phrase)

Entries:
{entries_text}"""
                }
            ],
        )

        # Extract tool use result
        for block in response.content:
            if block.type == "tool_use":
                return block.input.get("results", [])

        return []
    except Exception as e:
        print(f"Error in batch extraction: {e}")
        return []


def run_llm_extraction(df: pd.DataFrame, batch_progress_callback=None) -> pd.DataFrame:
    """
    Runs extraction over the dataframe in batches using Claude.
    """
    df_out = df.copy()

    # Initialize columns
    for col in ["is_meeting", "is_active_present_tense", "begins_with_verb"]:
        if col not in df_out.columns:
            df_out[col] = False
    if "attendees" not in df_out.columns:
        df_out["attendees"] = [[] for _ in range(len(df_out))]

    # Build list of entries to process
    all_entries = []
    for index, row in df_out.iterrows():
        entry_text = str(row.get("Time Entry", "")).strip()
        first_name = str(row.get("First Name", "")).strip()
        last_name = str(row.get("Last Name", "")).strip()
        author = f"{first_name} {last_name}".strip()

        if entry_text and entry_text != "nan":
            all_entries.append({
                "index": index,
                "author": author,
                "text": entry_text
            })

    total = len(all_entries)
    processed = 0

    # Process in batches
    for i in range(0, total, BATCH_SIZE):
        batch = all_entries[i:i + BATCH_SIZE]
        results = extract_features_batch(batch)

        # Map results back to dataframe
        for r in results:
            idx = r.get("index")
            if idx is not None and idx in df_out.index:
                df_out.at[idx, "is_meeting"] = r.get("is_meeting", False)
                df_out.at[idx, "attendees"] = r.get("attendees", [])
                df_out.at[idx, "is_active_present_tense"] = r.get("is_active_present_tense", False)
                df_out.at[idx, "begins_with_verb"] = r.get("begins_with_verb", False)

        processed += len(batch)
        if batch_progress_callback:
            batch_progress_callback(processed, total)

    return df_out
