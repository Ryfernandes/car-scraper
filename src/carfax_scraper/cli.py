from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .csv_store import CSV_FIELDS, append_if_new
from .scraper import BotProtectionError, ScrapeError, scrape_vehicle, vehicle_links_from_text


DEFAULT_LINKS_FILE = Path("carfax_links.txt")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scrape Carfax vehicle links into an aggregated CSV."
    )
    parser.add_argument("url", nargs="?", help="Specific Carfax vehicle URL to scrape.")
    parser.add_argument(
        "-o",
        "--output",
        default="carfax_cars.csv",
        type=Path,
        help="Aggregated CSV path. Defaults to ./carfax_cars.csv.",
    )
    parser.add_argument(
        "--links-file",
        type=Path,
        help="Text file containing Carfax vehicle URLs. Defaults to ./carfax_links.txt when no URL is provided.",
    )
    args = parser.parse_args(argv)

    try:
        urls = urls_to_scrape(args.url, args.links_file)
    except ScrapeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if not urls:
        print("No URLs provided.", file=sys.stderr)
        return 2

    return scrape_urls(urls, args.output)


def urls_to_scrape(url: str | None, links_file: Path | None) -> list[str]:
    if links_file is not None:
        return read_links_file(links_file)
    if url:
        return [url]
    if DEFAULT_LINKS_FILE.exists():
        return read_links_file(DEFAULT_LINKS_FILE)

    entered_url = input("Enter a Carfax vehicle link: ").strip()
    return [entered_url] if entered_url else []


def read_links_file(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScrapeError(f"Could not read links file {path}: {exc}") from exc

    links = vehicle_links_from_text(text)
    if not links:
        raise ScrapeError(f"No Carfax vehicle links found in {path}.")
    return links


def scrape_urls(urls: list[str], output_path: Path) -> int:
    added_count = 0
    skipped_count = 0
    failed_count = 0
    for index, url in enumerate(urls, start=1):
        if len(urls) > 1:
            print(f"\n[{index}/{len(urls)}] {url}")

        result = scrape_one_vehicle(url, output_path)
        if result == "added":
            added_count += 1
        elif result == "skipped":
            skipped_count += 1
        else:
            failed_count += 1

    if len(urls) > 1:
        print(
            f"\nComplete: {added_count} added, {skipped_count} already present, "
            f"{failed_count} failed."
        )
    return 0 if failed_count == 0 else 1


def scrape_one_vehicle(url: str, output_path: Path) -> str:
    try:
        row = scrape_vehicle(url)
    except BotProtectionError as exc:
        print(f"Could not scrape this page: {exc}", file=sys.stderr)
        return "failed"
    except ScrapeError as exc:
        print(f"Could not scrape this page: {exc}", file=sys.stderr)
        return "failed"

    print_vehicle(row)
    added = append_if_new(row, output_path)
    if added:
        print(f"\nAdded row to {output_path}")
        return "added"

    print(f"\nSkipped CSV append because this link already exists in {output_path}")
    return "skipped"


def print_vehicle(row: dict[str, str]) -> None:
    print("\nScraped vehicle data:")
    width = max(len(field) for field in CSV_FIELDS)
    for field in CSV_FIELDS:
        print(f"{field:<{width}}  {row.get(field, '')}")
