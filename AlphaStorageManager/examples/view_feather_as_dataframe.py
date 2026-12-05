import sys
import pandas as pd

if len(sys.argv) < 2:
    print("Usage: python view_feather_as_dataframe.py <path_to_feather_file>")
    sys.exit(1)

feather_path = sys.argv[1]

try:
    df = pd.read_feather(feather_path)
    print(f"\nDataFrame loaded from: {feather_path}\n")
    print(df)
except Exception as e:
    print(f"Error reading feather file: {e}")
    sys.exit(2)
