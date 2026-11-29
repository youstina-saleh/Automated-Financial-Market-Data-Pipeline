import json
from pathlib import Path

checkpoint_dir = Path(__file__).resolve().parent.parent / "data"
checkpoint_dir.mkdir(parents=True, exist_ok=True)

checkpoint_file = checkpoint_dir / "checkpoints.json"


def load_checkpoint():
    if not checkpoint_file.exists():
        return {}

    with open(checkpoint_file, "r", encoding="utf-8") as file:
        return json.load(file)


def update_checkpoint(symbol, last_date):
    checkpoints = load_checkpoint()

    checkpoints[symbol] = last_date

    with open(checkpoint_file, "w", encoding="utf-8") as file:
        json.dump(checkpoints, file, indent=4)