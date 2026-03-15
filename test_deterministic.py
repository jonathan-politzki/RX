import pandas as pd
from core.deterministic import run_deterministic_checks

df = pd.read_excel('A&M DTR Entries - AI Example 2026.03.09 1900.xlsx')
df_checked = run_deterministic_checks(df)
print(df_checked[['First Name', 'Last Name', 'Hours', 'Deterministic_Errors']].head(30))
