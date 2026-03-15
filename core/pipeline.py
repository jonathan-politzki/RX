import pandas as pd
from core.deterministic import run_deterministic_checks
from core.llm_review import run_llm_review
from core.cross_referencing import run_cross_referencing


def process_billing_file(df: pd.DataFrame, progress_callback=None) -> pd.DataFrame:
    """
    3-stage pipeline:
    1. Deterministic checks (fast, free, catches the obvious stuff)
    2. LLM review (one smart pass — tense, vagueness, reasonableness, corrections)
    3. Cross-referencing (uses LLM's meeting/attendee data to check consistency)
    """
    # Stage 1: Deterministic rules
    if progress_callback:
        progress_callback("Running deterministic checks...", 5)
    df = run_deterministic_checks(df)

    # Stage 2: Smart LLM review (replaces old extract + correct two-pass)
    if progress_callback:
        progress_callback("AI review in progress...", 15)

    def review_cb(current, total):
        if progress_callback:
            pct = 15 + int((current / total) * 60)
            progress_callback(f"AI reviewing entries ({current}/{total})...", pct)

    df = run_llm_review(df, batch_progress_callback=review_cb)

    # Stage 3: Cross-referencing (meetings, attendees, hours matching)
    if progress_callback:
        progress_callback("Cross-referencing meetings and attendees...", 80)
    df = run_cross_referencing(df)

    # Combine all errors into final summary
    if progress_callback:
        progress_callback("Compiling results...", 95)
    df = _compile_final_output(df)

    if progress_callback:
        progress_callback("Processing complete.", 100)

    return df


def _compile_final_output(df: pd.DataFrame) -> pd.DataFrame:
    """Merge all error sources into the final Error Flag / Notes column."""
    df_out = df.copy()

    if "Error Flag / Notes" not in df_out.columns:
        df_out["Error Flag / Notes"] = ""

    for index, row in df_out.iterrows():
        all_errors = []

        # Deterministic errors
        det = row.get("Deterministic_Errors", [])
        if isinstance(det, list):
            all_errors.extend(det)

        # LLM-found errors
        llm = row.get("LLM_Errors", [])
        if isinstance(llm, list):
            all_errors.extend(llm)

        # Cross-ref errors
        xref = row.get("Cross_Ref_Errors", [])
        if isinstance(xref, list):
            all_errors.extend(xref)

        if all_errors:
            # Deduplicate similar errors
            seen = set()
            unique_errors = []
            for e in all_errors:
                e_lower = e.lower().strip()
                if e_lower not in seen:
                    seen.add(e_lower)
                    unique_errors.append(e)
            df_out.at[index, "Error Flag / Notes"] = "; ".join(unique_errors)
        else:
            df_out.at[index, "Error Flag / Notes"] = "✓ CORRECT"

        # Make sure Suggested Entry has a value
        if not str(row.get("Suggested Entry", "")).strip():
            df_out.at[index, "Suggested Entry"] = str(row.get("Time Entry", ""))

    return df_out
