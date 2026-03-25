import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import json

import pandas as pd

DATA_ROOT = os.path.join(os.path.dirname(__file__), "..", "data")

FOLDERS = [
    "business_partners",
    "products",
    "sales_order_headers",
    "outbound_delivery_headers",
    "billing_document_headers",
    "payments_accounts_receivable",
]


def get_first_row(folder_name: str) -> dict | None:
    folder_path = os.path.join(DATA_ROOT, folder_name)
    if not os.path.exists(folder_path):
        return {"ERROR": f"Folder not found: {folder_path}"}

    files = [f for f in os.listdir(folder_path) if f.endswith(".jsonl") or f.endswith(".json")]
    if not files:
        return {"ERROR": f"No .jsonl files found in {folder_path}"}

    filepath = os.path.join(folder_path, sorted(files)[0])
    try:
        df = pd.read_json(filepath, lines=True, nrows=1, dtype=str)
        if df.empty:
            return {"ERROR": "File is empty"}
        return df.iloc[0].to_dict()
    except Exception as e:
        return {"ERROR": str(e)}


if __name__ == "__main__":
    print("\n" + "="*60)
    print("KEY DISCOVERY REPORT")
    print("="*60)
    for folder in FOLDERS:
        print(f"\nFOLDER: {folder}")
        print("-" * 40)
        row = get_first_row(folder)
        if "ERROR" in row:
            print(f"  !! {row['ERROR']}")
        else:
            for key, value in row.items():
                # Truncate long values
                display_val = str(value)[:60] + "..." if len(str(value)) > 60 else str(value)
                print(f"  {key:<45} = {display_val}")
    print("\n" + "="*60)
    print("Use these exact key names in your transform_* functions.")
    print("="*60 + "\n")
