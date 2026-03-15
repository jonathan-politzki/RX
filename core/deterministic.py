import pandas as pd
import numpy as np
import re
from collections import defaultdict


def run_deterministic_checks(df: pd.DataFrame) -> pd.DataFrame:
    """
    Run deterministic rules on the dataframe and add a list of errors for each row.
    """
    df_out = df.copy()

    if "Deterministic_Errors" not in df_out.columns:
        df_out["Deterministic_Errors"] = [[] for _ in range(len(df_out))]

    # Build matter code lookup for consistency check
    matter_lookup = _build_matter_code_lookup(df_out)

    for index, row in df_out.iterrows():
        errors = []

        entry_text = str(row.get("Time Entry", "")).strip()
        hours_raw = row.get("Hours")

        # 1. Missing values
        required_cols = ["First Name", "Last Name", "Date", "Week Ending Date", "Time Entry", "Hours"]
        for col in required_cols:
            if pd.isna(row.get(col)) or str(row.get(col)).strip() == "":
                errors.append(f"Missing required field: {col}")

        # 2. Terminal punctuation (no LLM needed)
        if entry_text and entry_text[-1] in ".!?":
            errors.append("Entry ends with terminal punctuation (should have no period)")

        # 3. Hours validation
        try:
            hours = float(hours_raw)
            if pd.isna(hours):
                errors.append("Hours is missing or not a number")
            else:
                if hours <= 0:
                    errors.append(f"Hours ({hours}) must be greater than 0")
                if not np.isclose(hours * 10, round(hours * 10)):
                    errors.append(f"Hours ({hours}) not in 0.1 increments")
        except (ValueError, TypeError):
            if not pd.isna(hours_raw):
                errors.append(f"Invalid Hours format: {hours_raw}")

        # 4. Date boundary check — entry date must be within the week-ending period
        try:
            date = pd.to_datetime(row.get("Date"))
            we_date = pd.to_datetime(row.get("Week Ending Date"))

            if pd.notna(date) and pd.notna(we_date):
                if date > we_date:
                    errors.append(
                        f"Date ({date.strftime('%m/%d/%y')}) is after Week Ending Date ({we_date.strftime('%m/%d/%y')})"
                    )
                week_start = we_date - pd.Timedelta(days=6)
                if date < week_start:
                    errors.append(
                        f"Date ({date.strftime('%m/%d/%y')}) is before the week starting {week_start.strftime('%m/%d/%y')} for Week Ending {we_date.strftime('%m/%d/%y')}"
                    )
        except Exception:
            errors.append("Date parsing error")

        # 5. Naming convention check — names in entries should be "J. Holloway" not "James H."
        #    Pattern: first name + last initial (e.g., "James H." or "Sarah K.")
        bad_name_pattern = re.findall(
            r'\b([A-Z][a-z]{2,})\s+([A-Z])\.', entry_text
        )
        if bad_name_pattern:
            for first, last_init in bad_name_pattern:
                errors.append(
                    f"Name '{first} {last_init}.' uses wrong format — should be '{first[0]}. [LastName]'"
                )

        # 6. Matter code ↔ description consistency
        matter_code = str(row.get("Matter Code", "")).strip()
        matter_desc = str(row.get("Matter Description", "")).strip()
        if matter_code and matter_desc and matter_code in matter_lookup:
            expected_desc = matter_lookup[matter_code]
            if expected_desc and matter_desc != expected_desc:
                errors.append(
                    f"Matter code {matter_code} usually maps to '{expected_desc}' but this row has '{matter_desc}'"
                )

        # 7. Vagueness heuristic — flag very short entries
        word_count = len(entry_text.split())
        if entry_text and word_count <= 4:
            errors.append(f"Entry appears too vague ({word_count} words) — add specifics about work performed")

        # 8. Hours reasonableness for simple tasks
        try:
            hours = float(hours_raw) if not pd.isna(hours_raw) else 0
            lower = entry_text.lower()
            if hours > 0.5 and any(
                kw in lower for kw in ["send email", "follow-up email", "send follow-up", "forward email"]
            ):
                errors.append(f"Hours ({hours}) seem high for an email task")
        except (ValueError, TypeError):
            pass

        df_out.at[index, "Deterministic_Errors"] = errors

    return df_out


def _build_matter_code_lookup(df: pd.DataFrame) -> dict:
    """
    Build a lookup of matter_code -> expected matter_description.
    Only flags if a code maps to exactly one description everywhere else,
    meaning this row is the odd one out. If a code legitimately maps to
    multiple descriptions, we don't flag anything.
    """
    counts = defaultdict(lambda: defaultdict(int))
    for _, row in df.iterrows():
        code = str(row.get("Matter Code", "")).strip()
        desc = str(row.get("Matter Description", "")).strip()
        if code and desc and code != "nan" and desc != "nan":
            counts[code][desc] += 1

    lookup = {}
    for code, desc_counts in counts.items():
        if len(desc_counts) == 2:
            # Two descriptions: only flag the minority one
            sorted_descs = sorted(desc_counts.items(), key=lambda x: x[1], reverse=True)
            majority_desc, majority_count = sorted_descs[0]
            _, minority_count = sorted_descs[1]
            # Only flag if minority is clearly an outlier (appears once or twice)
            if minority_count <= 2 and majority_count >= 3:
                lookup[code] = majority_desc
        elif len(desc_counts) == 1:
            # Only one description for this code — nothing to flag
            pass
    return lookup
