#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from pathlib import Path
from typing import Any


DEFAULT_INPUT = Path("page_sources")
DEFAULT_OUTPUT = Path("carfax_listings.csv")
DEFAULT_JSON_OUTPUT = Path("carfax_listings.json")

CSV_FIELDS = [
    "Source File",
    "Source Page",
    "Source Search Make",
    "Source Search Model",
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
    "MPG City",
    "MPG Highway",
    "MPG Combined",
    "Carfax Link",
    "VIN",
    "Stock Number",
    "Listing ID",
    "Distance to Dealer",
    "One Owner",
    "No Accidents",
    "Personal Use",
    "Service Records",
    "Accident/History",
    "Vehicle Use History",
    "Owner History",
    "Service History",
    "Dealer Name",
    "Dealer Full Address",
    "Dealership Listing Link",
    "Dealer Inventory Link",
    "Dealer Phone",
    "Dealer Rating",
    "Dealer Review Count",
    "Dealer Review Rating",
    "Dealer Review Date",
    "Dealer Review Comment",
    "Dealer Badge",
    "Certified Pre-Owned",
    "Vehicle Condition",
    "Body Type",
    "Drivetrain",
    "Transmission",
    "Engine",
    "Displacement",
    "First Seen",
    "Follow Count",
    "Image Count",
    "First Photo",
    "Top Options",
    "Atom Top Options",
    "Price History",
    "Monthly Payment Estimate",
    "Fees",
    "Reliability",
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract CARFAX listings from saved vehicles JSON response files."
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=DEFAULT_INPUT,
        help=f"Saved CARFAX vehicles JSON file or directory. Defaults to {DEFAULT_INPUT}.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"CSV output path. Defaults to {DEFAULT_OUTPUT}.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        type=Path,
        default=DEFAULT_JSON_OUTPUT,
        help=f"Cumulative JSON output path. Defaults to {DEFAULT_JSON_OUTPUT}.",
    )
    args = parser.parse_args()

    try:
        source_pages = read_source_pages(args.input)
    except OSError as exc:
        print(f"Could not read {args.input}: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON: {exc}", file=sys.stderr)
        return 2

    rows: list[dict[str, str]] = []
    for source_page in source_pages:
        rows.extend(
            normalize_listing(listing, source_page)
            for listing in extract_listings(source_page["payload"])
        )

    rows, duplicate_count = dedupe_rows(rows)
    if not rows:
        print("No listings found. Expected top-level 'listings' arrays.", file=sys.stderr)
        return 1

    write_csv(rows, args.output)
    write_json(build_json_output(args.input, source_pages, rows), args.json_output)

    print(f"Read {len(source_pages)} JSON file(s) from {args.input}")
    print(f"Extracted {len(rows)} unique listings")
    if duplicate_count:
        print(f"Skipped {duplicate_count} duplicate listing(s)")
    print(f"Wrote CSV to {args.output}")
    print(f"Wrote cumulative JSON to {args.json_output}")
    return 0


def read_source_pages(input_path: Path) -> list[dict[str, Any]]:
    pages = []
    for path in source_files(input_path):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            pages.append({"path": path, "payload": payload})
    return pages


def source_files(input_path: Path) -> list[Path]:
    if input_path.is_dir():
        return sorted(
            (
                path
                for path in input_path.iterdir()
                if path.is_file() and path.suffix.lower() == ".json"
            ),
            key=natural_sort_key,
        )
    return [input_path]


def natural_sort_key(path: Path) -> list[int | str]:
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", path.name)
    ]


def extract_listings(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []

    listings = payload.get("listings")
    if not isinstance(listings, list):
        return []

    return [listing for listing in listings if isinstance(listing, dict)]


def normalize_listing(listing: dict[str, Any], source_page: dict[str, Any]) -> dict[str, str]:
    dealer = as_dict(listing.get("dealer"))
    images = as_dict(listing.get("images"))
    payload = as_dict(source_page.get("payload"))
    search_request = as_dict(payload.get("searchRequest"))

    row = {field: "" for field in CSV_FIELDS}
    row["Source File"] = value(source_page.get("path"))
    row["Source Page"] = value(payload.get("page"))
    row["Source Search Make"] = value(search_request.get("make"))
    row["Source Search Model"] = value(search_request.get("model"))
    row["Price"] = money(first(listing.get("currentPrice"), listing.get("listPrice"), listing.get("vehiclePrice")))
    row["Make"] = value(listing.get("make"))
    row["Model"] = value(listing.get("model"))
    row["Year"] = value(listing.get("year"))
    row["Trim"] = value(first(listing.get("trim"), listing.get("subTrim")))
    row["Fuel Type"] = value(listing.get("fuel"))
    row["Exterior"] = value(listing.get("exteriorColor"))
    row["Interior"] = value(listing.get("interiorColor"))
    row["Miles"] = number(listing.get("mileage"))
    row["MPG City"] = value(listing.get("mpgCity"))
    row["MPG Highway"] = value(listing.get("mpgHighway"))
    row["MPG Combined"] = value(listing.get("mpgCombined"))
    row["MPG"] = mpg(row["MPG City"], row["MPG Highway"], row["MPG Combined"])
    row["Carfax Link"] = value(listing.get("vdpUrl"))
    row["VIN"] = value(listing.get("vin"))
    row["Stock Number"] = value(listing.get("stockNumber"))
    row["Listing ID"] = value(listing.get("id"))
    row["Distance to Dealer"] = distance(listing.get("distanceToDealer"))
    row["One Owner"] = yes_no(listing.get("oneOwner"))
    row["No Accidents"] = yes_no(listing.get("noAccidents"))
    row["Personal Use"] = yes_no(listing.get("personalUse"))
    row["Service Records"] = yes_no(listing.get("serviceRecords"))
    row["Accident/History"] = history_summary(listing.get("accidentHistory"))
    row["Vehicle Use History"] = history_summary(listing.get("vehicleUseHistory"))
    row["Owner History"] = history_summary(listing.get("ownerHistory"))
    row["Service History"] = history_summary(listing.get("serviceHistory"))
    row["Dealer Name"] = value(dealer.get("name"))
    row["Dealer Full Address"] = dealer_address(dealer)
    row["Dealership Listing Link"] = value(dealer.get("cfxMicrositeUrl"))
    row["Dealer Inventory Link"] = value(dealer.get("dealerInventoryUrl"))
    row["Dealer Phone"] = phone(dealer.get("phone"))
    row["Dealer Rating"] = value(dealer.get("dealerAverageRating"))
    row["Dealer Review Count"] = value(dealer.get("dealerReviewCount"))
    row["Dealer Review Rating"] = value(dealer.get("dealerReviewRating"))
    row["Dealer Review Date"] = value(dealer.get("dealerReviewDate"))
    row["Dealer Review Comment"] = value(dealer.get("dealerReviewComments"))
    row["Dealer Badge"] = value(first(dealer.get("dealerBadgingExperience"), listing.get("dealerBadgingExperience")))
    row["Certified Pre-Owned"] = certified(listing)
    row["Vehicle Condition"] = value(listing.get("vehicleCondition"))
    row["Body Type"] = value(listing.get("bodytype"))
    row["Drivetrain"] = value(listing.get("drivetype"))
    row["Transmission"] = value(listing.get("transmission"))
    row["Engine"] = value(listing.get("engine"))
    row["Displacement"] = value(listing.get("displacement"))
    row["First Seen"] = value(listing.get("firstSeen"))
    row["Follow Count"] = value(listing.get("followCount"))
    row["Image Count"] = value(listing.get("imageCount"))
    row["First Photo"] = value(
        nested(images, "firstPhoto.large")
        or nested(images, "firstPhoto.medium")
        or first_from_list(images.get("large"))
        or first_from_list(images.get("medium"))
    )
    row["Top Options"] = joined(listing.get("topOptions"))
    row["Atom Top Options"] = joined(listing.get("atomTopOptions"))
    row["Price History"] = price_history(listing.get("priceHistory"))
    row["Monthly Payment Estimate"] = payment_estimate(listing.get("monthlyPaymentEstimate"))
    row["Fees"] = fees(listing.get("fees"))
    row["Reliability"] = reliability(first(listing.get("reliabilityV2"), listing.get("reliability")))
    return row


def dedupe_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int]:
    seen: set[str] = set()
    kept: list[dict[str, str]] = []
    duplicate_count = 0

    for row in rows:
        key = first(row.get("Listing ID"), row.get("VIN"), row.get("Carfax Link"))
        if key and key in seen:
            duplicate_count += 1
            continue
        if key:
            seen.add(key)
        kept.append(row)

    return kept, duplicate_count


def build_json_output(
    input_path: Path,
    source_pages: list[dict[str, Any]],
    rows: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "source": value(input_path),
        "sourceFileCount": len(source_pages),
        "listingCount": len(rows),
        "sources": [source_metadata(source_page) for source_page in source_pages],
        "listings": rows,
    }


def source_metadata(source_page: dict[str, Any]) -> dict[str, Any]:
    path = source_page["path"]
    payload = as_dict(source_page["payload"])
    return {
        "file": value(path),
        "page": payload.get("page"),
        "pageSize": payload.get("pageSize"),
        "listingCount": len(extract_listings(payload)),
        "totalListingCount": payload.get("totalListingCount"),
        "totalPageCount": payload.get("totalPageCount"),
        "searchRequest": payload.get("searchRequest", {}),
        "searchArea": payload.get("searchArea", {}),
    }


def first(*items: Any) -> Any:
    for item in items:
        if present(item):
            return item
    return None


def present(item: Any) -> bool:
    return item is not None and item != "" and item != [] and item != {}


def as_dict(item: Any) -> dict[str, Any]:
    return item if isinstance(item, dict) else {}


def nested(item: dict[str, Any], path: str) -> Any:
    current: Any = item
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def first_from_list(item: Any) -> Any:
    return item[0] if isinstance(item, list) and item else None


def value(item: Any) -> str:
    if item is None:
        return ""
    if isinstance(item, bool):
        return "Yes" if item else "No"
    if isinstance(item, (dict, list)):
        return clean(json.dumps(item, ensure_ascii=False))
    return clean(str(item))


def clean(text: str) -> str:
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u2022", ";")
    text = text.replace("&bull;", ";")
    return re.sub(r"\s+", " ", text).strip()


def number(item: Any) -> str:
    parsed = numeric(item)
    return f"{parsed:,.0f}" if parsed is not None else value(item)


def numeric(item: Any) -> float | None:
    if isinstance(item, bool):
        return None
    if isinstance(item, (int, float)):
        return float(item)

    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", value(item))
    return float(match.group(0).replace(",", "")) if match else None


def money(item: Any) -> str:
    parsed = numeric(item)
    return f"${parsed:,.0f}" if parsed is not None else value(item)


def signed_money(item: Any) -> str:
    parsed = numeric(item)
    if parsed is None:
        return value(item)
    sign = "-" if parsed < 0 else "+"
    return f"{sign}${abs(parsed):,.0f}"


def mpg(city: str, highway: str, combined: str) -> str:
    if city and highway and combined:
        return f"{city}/{highway}/{combined}"
    if city and highway:
        return f"{city}/{highway}"
    return combined


def distance(item: Any) -> str:
    parsed = numeric(item)
    if parsed is None:
        return value(item)
    return f"{parsed:.1f} mi" if parsed % 1 else f"{parsed:,.0f} mi"


def yes_no(item: Any) -> str:
    if item is None:
        return ""
    if isinstance(item, bool):
        return "Yes" if item else "No"
    if isinstance(item, (int, float)):
        return "Yes" if item else "No"
    lowered = value(item).lower()
    if lowered in {"true", "yes", "1"}:
        return "Yes"
    if lowered in {"false", "no", "0"}:
        return "No"
    return value(item)


def phone(item: Any) -> str:
    text = value(item)
    digits = re.sub(r"\D", "", text)
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return text


def dealer_address(dealer: dict[str, Any]) -> str:
    return ", ".join(
        part
        for part in [
            value(dealer.get("address")),
            value(dealer.get("city")),
            value(dealer.get("state")),
            value(dealer.get("zip")),
        ]
        if part
    )


def certified(listing: dict[str, Any]) -> str:
    if "certified" in listing:
        return yes_no(listing.get("certified"))
    cpo = listing.get("cpoData")
    return "Yes" if isinstance(cpo, dict) and present(cpo) else ""


def history_summary(item: Any) -> str:
    if not isinstance(item, dict):
        return value(item)

    parts: list[str] = []
    for key in ("text", "summary"):
        if present(item.get(key)):
            parts.append(value(item[key]))

    accident_summaries = item.get("accidentSummary")
    if isinstance(accident_summaries, list):
        parts.extend(value(summary) for summary in accident_summaries if present(summary))

    histories = item.get("history")
    if isinstance(histories, list):
        parts.extend(history_record(record) for record in histories if isinstance(record, dict))

    if present(item.get("number")):
        parts.append(f"records: {value(item['number'])}")

    return unique_join(parts, " | ")


def history_record(record: dict[str, Any]) -> str:
    fields = [
        "ownerNumber",
        "purchaseDate",
        "endOwnershipDate",
        "city",
        "state",
        "averageMilesPerYear",
        "useType",
        "date",
        "odometerReading",
        "description",
        "source",
    ]
    parts = []
    for field in fields:
        if present(record.get(field)):
            parts.append(f"{label(field)}: {value(record[field])}")
    return ", ".join(parts)


def label(field: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", r" \1", field).lower()


def unique_join(items: list[str], separator: str) -> str:
    seen: set[str] = set()
    kept: list[str] = []
    for item in items:
        cleaned = clean(item)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            kept.append(cleaned)
    return separator.join(kept)


def joined(item: Any) -> str:
    if isinstance(item, list):
        return "; ".join(value(part) for part in item if present(part))
    return value(item)


def price_history(item: Any) -> str:
    if not isinstance(item, list):
        return value(item)

    entries = []
    for record in item:
        if not isinstance(record, dict):
            continue
        date = value(record.get("date"))
        price = money(record.get("listPrice"))
        delta = signed_money(record.get("difference")) if present(record.get("difference")) else ""
        entry = " ".join(part for part in [date, price] if part)
        if delta:
            entry = f"{entry} ({delta})" if entry else delta
        if entry:
            entries.append(entry)
    return "; ".join(entries)


def payment_estimate(item: Any) -> str:
    if not isinstance(item, dict):
        return value(item)

    parts = []
    if present(item.get("monthlyPayment")):
        parts.append(f"monthly: {money(item['monthlyPayment'])}")
    if present(item.get("downPaymentAmount")):
        parts.append(f"down: {money(item['downPaymentAmount'])}")
    if present(item.get("loanAmount")):
        parts.append(f"loan: {money(item['loanAmount'])}")
    if present(item.get("interestRate")):
        parts.append(f"interest: {value(item['interestRate'])}%")
    if present(item.get("termInMonths")):
        parts.append(f"term: {value(item['termInMonths'])} months")
    return "; ".join(parts)


def fees(item: Any) -> str:
    if not isinstance(item, list):
        return value(item)

    entries = []
    for fee in item:
        if isinstance(fee, dict):
            fee_type = value(fee.get("feeType"))
            amount = money(fee.get("fee"))
            entries.append(": ".join(part for part in [fee_type, amount] if part))
        elif present(fee):
            entries.append(value(fee))
    return "; ".join(entry for entry in entries if entry)


def reliability(item: Any) -> str:
    if not isinstance(item, dict):
        return value(item)

    parts = []
    for key in ("overallReliabilityBadge", "costBadge", "riskBadge", "averageCost"):
        if present(item.get(key)):
            parts.append(f"{label(key)}: {value(item[key])}")

    impact_factors = item.get("reliabilityImpactFactors")
    if isinstance(impact_factors, list):
        for factor in impact_factors:
            if isinstance(factor, dict):
                text = first(factor.get("descriptiveText"), factor.get("subText"), factor.get("key"))
                if present(text):
                    parts.append(value(text))
            elif present(factor):
                parts.append(value(factor))

    return unique_join(parts, " | ")


def write_csv(rows: list[dict[str, str]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_json(data: Any, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
