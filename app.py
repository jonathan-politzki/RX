import streamlit as st
import pandas as pd
import io
from core.pipeline import process_billing_file

st.set_page_config(
    page_title="Billing Review System",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Strict, utilitarian enterprise styling
st.markdown("""
<style>
    /* Remove padding and margins for higher data density */
    .block-container {
        padding-top: 2rem !important;
        padding-bottom: 0rem !important;
        max-width: 100% !important;
    }
    
    /* System fonts, no custom web fonts */
    * {
        font-family: Arial, Helvetica, sans-serif !important;
    }
    
    /* Sharp corners, no drop shadows */
    .stButton > button {
        border-radius: 0px !important;
        border: 1px solid #333 !important;
        background-color: #f0f0f0 !important;
        color: #000 !important;
        font-weight: normal !important;
    }
    
    .stButton > button:hover {
        background-color: #e0e0e0 !important;
        border-color: #000 !important;
    }

    /* Minimal headers */
    h1, h2, h3 {
        color: #000000 !important;
        font-weight: 600 !important;
    }
    
    h1 {
        font-size: 1.5rem !important;
        border-bottom: 1px solid #ccc;
        padding-bottom: 0.5rem;
        margin-bottom: 1rem;
    }
    
    h3 {
        font-size: 1.1rem !important;
        margin-top: 1.5rem !important;
    }
    
    /* Utilitarian metrics */
    div[data-testid="metric-container"] {
        border-left: 3px solid #666;
        padding-left: 10px;
    }
    div[data-testid="metric-container"] label {
        color: #666 !important;
        font-size: 0.8rem !important;
    }
    div[data-testid="metric-container"] div[data-testid="stMetricValue"] {
        font-size: 1.4rem !important;
        color: #000 !important;
    }
</style>
""", unsafe_allow_html=True)

st.title("Automated Billing Review System")

uploaded_file = st.file_uploader("Select DTR Export (.xlsx)", type=["xlsx"])

if uploaded_file is not None:
    df = pd.read_excel(uploaded_file)
    
    col1, col2 = st.columns([1, 8])
    with col1:
        run_btn = st.button("Execute Audit")
        
    if run_btn:
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        def update_progress(message, pct):
            status_text.text(f"System Status: {message}")
            progress_bar.progress(pct)
            
        df_processed = process_billing_file(df, progress_callback=update_progress)
            
        status_text.text("System Status: Processing Complete.")
        progress_bar.empty() # Remove progress bar when done
        
        # Calculate strict metrics
        total_entries = len(df_processed)
        error_rows = df_processed[~df_processed["Error Flag / Notes"].str.contains("✓ CORRECT", na=False)]
        num_errors = len(error_rows)
        compliance_rate = ((total_entries - num_errors) / total_entries) * 100 if total_entries > 0 else 0
        
        st.markdown("### Audit Results")
        
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Records", total_entries)
        m2.metric("Flagged Exceptions", num_errors)
        m3.metric("Clean Records", total_entries - num_errors)
        m4.metric("Compliance Rate", f"{compliance_rate:.1f}%")
        
        # Dense data table formatting
        def highlight_exceptions(row):
            if "✓ CORRECT" not in str(row.get("Error Flag / Notes", "")):
                # Subtle yellow/grey highlight for errors, standard enterprise practice
                return ['background-color: #fff2cc'] * len(row)
            return [''] * len(row)
            
        display_cols = ["First Name", "Last Name", "Date", "Hours", "Time Entry", "Suggested Entry", "Error Flag / Notes"]
        display_cols = [c for c in display_cols if c in df_processed.columns]
        
        st.dataframe(
            df_processed[display_cols].style.apply(highlight_exceptions, axis=1), 
            use_container_width=True,
            height=600
        )
        
        # Export Logic
        st.markdown("### Data Export")
        
        internal_cols = ["Deterministic_Errors", "is_meeting", "attendees", "has_terminal_punctuation",
                         "is_active_present_tense", "begins_with_verb", "Cross_Ref_Errors",
                         "Standard_Author_Name", "LLM_Errors"]
        export_cols = [c for c in df_processed.columns if c not in internal_cols]
        df_export = df_processed[export_cols]
        
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df_export.to_excel(writer, index=False, sheet_name='Audited Records')
            
        st.download_button(
            label="Download Audited File (.xlsx)",
            data=buffer.getvalue(),
            file_name="Audited_DTR_Export.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
else:
    st.markdown("### System Initialization")
    st.text("Awaiting data input. Please upload a valid daily time reporting (DTR) extract.")
    st.dataframe(pd.DataFrame(columns=["First Name", "Last Name", "Date", "Matter Code", "Time Entry", "Hours"]), height=200)
