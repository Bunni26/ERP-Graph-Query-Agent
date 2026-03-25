import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


DATA_ROOT = os.path.join(os.path.dirname(__file__), "..", "data")


def find_csv_files(root: str) -> dict[str, list[str]]:
    result = {}
    for dirpath, dirnames, filenames in os.walk(root):
        data_files = [
            f for f in filenames
            if f.endswith(".jsonl") or f.endswith(".json") or f.endswith(".csv")
        ]
        if data_files:
            folder_name = os.path.relpath(dirpath, root)
            result[folder_name] = data_files
    return result


def inspect_file(filepath: str) -> dict:
    filename = os.path.basename(filepath)
    ext = os.path.splitext(filename)[1].lower()
    try:
        if ext == ".jsonl" or ext == ".json":
            df = pd.read_json(filepath, lines=True, nrows=5, dtype=str)
        elif ext == ".csv":
            df = pd.read_csv(filepath, nrows=5, low_memory=False)
        else:
            return {"path": filepath, "error": f"Unsupported file type: {ext}"}

        df.columns = [c.strip() for c in df.columns]
        return {
            "path": filepath,
            "format": ext,
            "columns": list(df.columns),
            "row_count_preview": len(df),
            "null_counts": {
                col: int(df[col].isna().sum())
                for col in df.columns
                if df[col].isna().sum() > 0
            },
            "sample_values": {
                col: str(df[col].iloc[0]) if len(df) > 0 else "N/A"
                for col in list(df.columns)[:5]
            },
        }
    except Exception as e:
        return {"path": filepath, "error": str(e)}


if __name__ == "__main__":
    data_root_abs = os.path.abspath(DATA_ROOT)
    if not os.path.isdir(data_root_abs):
        print(f"ERROR: data/ folder not found at {data_root_abs}. Please place your CSV files in backend/data/")
        raise SystemExit(1)

    folders = find_csv_files(data_root_abs)
    total_files = 0

    for folder_name, filenames in folders.items():
        print(f"=== FOLDER: {folder_name} ===")
        folder_path = os.path.join(data_root_abs, folder_name)
        for filename in filenames:
            total_files += 1
            filepath = os.path.join(folder_path, filename)
            summary = inspect_file(filepath)
            print(f"File: {filename}")
            if "error" in summary:
                print(f"Error: {summary['error']}")
                continue
            print(f"Columns: {summary['columns']}")
            if summary["null_counts"]:
                print(f"Nulls: {summary['null_counts']}")
            print(f"Sample: {summary['sample_values']}")

    print(f"Total files: {total_files}")
    print(f"Total folders: {len(folders)}")
