from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .csv_store import CSV_FIELDS, append_if_new
from .scraper import BotProtectionError, ScrapeError, scrape_vehicle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scrape one Carfax vehicle link into an aggregated CSV."
    )
    parser.add_argument("url", nargs="?", help="Specific Carfax vehicle URL to scrape.")
    parser.add_argument(
        "-o",
        "--output",
        default="carfax_cars.csv",
        type=Path,
        help="Aggregated CSV path. Defaults to ./carfax_cars.csv.",
    )
    args = parser.parse_args(argv)

    url = args.url or input("Enter a Carfax vehicle link: ").strip()
    if not url:
        print("No URL provided.", file=sys.stderr)
        return 2

    try:
        row = scrape_vehicle(url)
    except BotProtectionError as exc:
        print(f"Could not scrape this page: {exc}", file=sys.stderr)
        return 1
    except ScrapeError as exc:
        print(f"Could not scrape this page: {exc}", file=sys.stderr)
        return 1

    print_vehicle(row)
    added = append_if_new(row, args.output)
    if added:
        print(f"\nAdded row to {args.output}")
    else:
        print(f"\nSkipped CSV append because this link already exists in {args.output}")

    return 0


def print_vehicle(row: dict[str, str]) -> None:
    print("\nScraped vehicle data:")
    width = max(len(field) for field in CSV_FIELDS)
    for field in CSV_FIELDS:
        print(f"{field:<{width}}  {row.get(field, '')}")
