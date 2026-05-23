from __future__ import annotations

import csv
from pathlib import Path
from typing import Mapping


CSV_FIELDS = [
    "Price",
    "Make",
    "Model",
    "Year",
    "Trim",
    "Fuel Type",
    "Exterior",
    "Interior",
    "Miles",
    "MPG",
    "Subaru Certified Pre-Owned?",
    "Link",
    "Location",
]


def append_if_new(row: Mapping[str, str], output_path: Path) -> bool:
    """Append row to output_path unless its Link already exists."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.exists() and _link_exists(row["Link"], output_path):
        return False

    write_header = not output_path.exists() or output_path.stat().st_size == 0
    with output_path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow({field: row.get(field, "") for field in CSV_FIELDS})

    return True


def _link_exists(link: str, output_path: Path) -> bool:
    with output_path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        return any(existing.get("Link") == link for existing in reader)
