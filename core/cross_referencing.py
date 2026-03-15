import pandas as pd
from collections import defaultdict
import datetime

def normalize_name(first_name: str, last_name: str) -> str:
    """Convert to First Initial. Last Name format (e.g., 'J. Holloway')"""
    if pd.isna(first_name) or pd.isna(last_name):
        return ""
    return f"{str(first_name).strip()[0]}. {str(last_name).strip()}"

def run_cross_referencing(df: pd.DataFrame) -> pd.DataFrame:
    """
    Analyzes meeting entries across employees to find missing attendees or mismatched hours.
    Expects dataframe to have 'is_meeting', 'attendees', 'Date', 'Hours', 'First Name', 'Last Name'.
    """
    df_out = df.copy()
    
    if "Cross_Ref_Errors" not in df_out.columns:
        df_out["Cross_Ref_Errors"] = [[] for _ in range(len(df_out))]
        
    # Standardize author name to match LLM attendee format
    df_out["Standard_Author_Name"] = df_out.apply(
        lambda row: normalize_name(row.get("First Name"), row.get("Last Name")), axis=1
    )
    
    # 1. Gather all meetings by Date and Attendees
    # To group meetings, we can create a "meeting signature": Date + Sorted Tuple of Attendees
    # Because there might be slight discrepancies in attendee lists between authors, 
    # we'll build a global index of all entries that are meetings.
    
    meeting_entries = []
    for index, row in df_out.iterrows():
        if row.get("is_meeting"):
            date_val = row.get("Date")
            # If date is timestamp, get date part
            if pd.notna(date_val) and isinstance(date_val, datetime.datetime):
                date_val = date_val.date()
                
            attendees = row.get("attendees", [])
            if not isinstance(attendees, list):
                attendees = []
                
            # Clean up and sort attendees for signature
            clean_attendees = sorted(list(set([str(a).strip() for a in attendees if a])))
            
            meeting_entries.append({
                "index": index,
                "date": date_val,
                "author": row.get("Standard_Author_Name"),
                "attendees": clean_attendees,
                "hours": row.get("Hours"),
                "matter_code": row.get("Matter Code")
            })

    # Find unique meetings by finding groups of entries with highly overlapping attendees on the same date and same matter
    # For simplicity in this prototype, we group exactly by (date, matter_code, tuple(clean_attendees))
    # A more advanced version would use fuzzy matching or graph connected components.
    
    meetings_by_signature = defaultdict(list)
    for me in meeting_entries:
        if not me["attendees"] or not me["date"]:
            continue
        # Signature
        sig = (str(me["date"]), str(me["matter_code"]), tuple(me["attendees"]))
        meetings_by_signature[sig].append(me)

    # 2. Check for discrepancies within grouped meetings
    for sig, entries in meetings_by_signature.items():
        date_str, matter_code, attendees_tuple = sig
        
        # Check hours consistency
        hours_set = set([e["hours"] for e in entries])
        has_hours_mismatch = len(hours_set) > 1
        
        # Check missing attendees
        # Which authors logged an entry for this meeting?
        authors_logged = set([e["author"] for e in entries])
        
        # Which attendees were listed but didn't log an entry?
        # (Assuming the attendees list represents standard names)
        # Note: Attendees list might contain names of people not in our dataset (e.g. clients)
        # So we only flag if the attendee exists *anywhere* in the original dataset as an employee.
        all_employees = set(df_out["Standard_Author_Name"].dropna().unique())
        
        for e in entries:
            idx = e["index"]
            errors = list(df_out.at[idx, "Cross_Ref_Errors"])
            
            if has_hours_mismatch:
                errors.append(f"Meeting hours mismatch among participants: logged hours are {list(hours_set)}")
                
            # Find attendees who didn't log
            missing_authors = []
            for att in attendees_tuple:
                # If the attendee is an employee but didn't log this meeting
                if att in all_employees and att not in authors_logged:
                    missing_authors.append(att)
                    
            if missing_authors:
                errors.append(f"Meeting attendees missing entries for this call: {', '.join(missing_authors)}")
                
            # Check if the author forgot to list themselves in their own entry
            if e["author"] not in attendees_tuple:
                 errors.append(f"Author ({e['author']}) omitted themselves from the attendee list.")

            df_out.at[idx, "Cross_Ref_Errors"] = errors

    return df_out
