import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

raw_dir = Path(__file__).resolve().parent.parent / "data" / "raw"
raw_dir.mkdir(parents=True, exist_ok=True)



def save_raw_data(symbol, data):

    file_path = raw_dir / f"{symbol}.json"

    existing_values = []

    # Read existing data if the file exists
    if file_path.exists():
        with open(file_path, "r", encoding="utf-8") as file:
            existing_data = json.load(file)

        existing_values = existing_data.get("values", [])

    # Merge old and new data using datetime as a unique key
    merged_values = {
        row["datetime"]: row
        for row in existing_values
    }

    for row in data["values"]:
        merged_values[row["datetime"]] = row

    # Create a separate copy of the API response
    merged_data = data.copy()

    # Sort dates from newest to oldest
    merged_data["values"] = [
        merged_values[date]
        for date in sorted(merged_values.keys(), reverse=True)
    ]

    # Save merged data
    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(merged_data, file, indent=4)

    logger.info("raw data saved for symbol=%s", symbol)

    return file_path


def get_latest_date(symbol):
    file_path = raw_dir / f"{symbol}.json"

    if not file_path.exists():
        return None

    with open(file_path, "r", encoding="utf-8") as file:
        data = json.load(file)

    dates = [
        row["datetime"]
        for row in data.get("values", [])
    ]

    return max(dates) if dates else None