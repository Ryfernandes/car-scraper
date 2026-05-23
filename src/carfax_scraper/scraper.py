from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Iterable

from .csv_store import CSV_FIELDS


class ScrapeError(Exception):
    """Base error for expected scraping failures."""


class BotProtectionError(ScrapeError):
    """Raised when Carfax returns a bot-protection page."""


@dataclass(frozen=True)
class Page:
    url: str
    html: str


def scrape_vehicle(url: str) -> dict[str, str]:
    normalized_url = normalize_link(url)
    page = fetch_page(normalized_url)
    row = parse_vehicle_page(page.html, normalized_url)
    missing = [field for field in ("Make", "Model", "Year") if not row.get(field)]
    if missing:
        raise ScrapeError(
            "missing required field(s): "
            + ", ".join(missing)
            + ". The page structure may have changed or the response may be incomplete."
        )
    return row


def fetch_page(url: str) -> Page:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        charset = exc.headers.get_content_charset() or "utf-8"
        body = exc.read()
        page_html = body.decode(charset, errors="replace")
        if is_bot_protection(page_html) or exc.headers.get("x-datadome"):
            raise BotProtectionError(
                f"Carfax returned bot protection while fetching {url} "
                f"(HTTP {exc.code}). This is not a links-file issue; Carfax is "
                "refusing the command-line request."
            ) from exc
        raise ScrapeError(f"HTTP {exc.code} while fetching {url}") from exc
    except urllib.error.URLError as exc:
        raise ScrapeError(f"network error while fetching {url}: {exc.reason}") from exc

    page_html = body.decode(charset, errors="replace")
    if is_bot_protection(page_html):
        raise BotProtectionError(
            "Carfax returned a bot-protection page. Try again from a network/session "
            "where Carfax allows the request."
        )
    return Page(url=url, html=page_html)


def parse_vehicle_page(page_html: str, url: str) -> dict[str, str]:
    scripts = ScriptExtractor.extract(page_html)
    json_objects = list(iter_embedded_json(scripts))
    flattened = list(flatten_json(json_objects))
    text = visible_text(page_html)

    row = {field: "" for field in CSV_FIELDS}
    row["Link"] = normalize_link(url)
    row["Price"] = format_price(find_value(flattened, PRICE_KEYS)) or regex_price(text)
    row["Make"] = clean(find_value(flattened, MAKE_KEYS))
    row["Model"] = clean(find_value(flattened, MODEL_KEYS))
    row["Year"] = format_year(find_value(flattened, YEAR_KEYS))
    row["Trim"] = clean(find_value(flattened, TRIM_KEYS))
    row["Fuel Type"] = clean(find_value(flattened, FUEL_KEYS))
    row["Exterior"] = clean_color(find_value(flattened, EXTERIOR_KEYS))
    row["Interior"] = clean_color(find_value(flattened, INTERIOR_KEYS))
    row["Miles"] = format_number(find_value(flattened, MILES_KEYS))
    row["MPG"] = format_mpg(flattened)
    row["Subaru Certified Pre-Owned?"] = certified_value(flattened, text)
    row["Location"] = format_location(flattened)

    fill_identity_from_title(row, text)
    return row


def normalize_link(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    if not parsed.scheme:
        parsed = urllib.parse.urlparse("https://" + url.strip())
    if "carfax.com" not in parsed.netloc.lower():
        raise ScrapeError("URL must be a carfax.com link.")
    clean_path = parsed.path.rstrip("/")
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, clean_path, "", "", ""))


def vehicle_links_from_text(text: str) -> list[str]:
    links = []
    seen = set()
    pattern = re.compile(r"https?://(?:www\.)?carfax\.com/vehicle/[A-Za-z0-9]+|/vehicle/[A-Za-z0-9]+")
    for match in pattern.finditer(text):
        link = urllib.parse.urljoin("https://www.carfax.com", match.group(0))
        try:
            normalized = normalize_link(link)
        except ScrapeError:
            continue
        if normalized not in seen:
            seen.add(normalized)
            links.append(normalized)
    return links


def is_bot_protection(page_html: str) -> bool:
    lowered = page_html.lower()
    return any(
        marker in lowered
        for marker in (
            "captcha-delivery.com",
            "please enable js and disable any ad blocker",
            "datadome",
            "we detected unusual activity",
            "automated (bot) activity",
        )
    )


class ScriptExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_script = False
        self._current: list[str] = []
        self.scripts: list[str] = []

    @classmethod
    def extract(cls, page_html: str) -> list[str]:
        parser = cls()
        parser.feed(page_html)
        return parser.scripts

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._in_script = True
            self._current = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_script:
            self._in_script = False
            script = "".join(self._current).strip()
            if script:
                self.scripts.append(script)

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._current.append(data)


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            stripped = data.strip()
            if stripped:
                self.parts.append(stripped)


def visible_text(page_html: str) -> str:
    parser = TextExtractor()
    parser.feed(page_html)
    return html.unescape(" ".join(parser.parts))


def iter_embedded_json(scripts: Iterable[str]) -> Iterable[Any]:
    for script in scripts:
        stripped = script.strip()
        if not stripped:
            continue

        for candidate in json_candidates(stripped):
            try:
                yield json.loads(candidate)
            except json.JSONDecodeError:
                continue


def json_candidates(script: str) -> Iterable[str]:
    if script.startswith("{") or script.startswith("["):
        yield script

    next_data = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        script,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if next_data:
        yield html.unescape(next_data.group(1))

    for marker in ("__NEXT_DATA__ =", "window.__INITIAL_STATE__ =", "window.__APOLLO_STATE__ ="):
        if marker in script:
            start = script.find(marker) + len(marker)
            yield from balanced_json_from(script[start:])

    yield from balanced_json_from(script)


def balanced_json_from(text: str) -> Iterable[str]:
    for start, char in enumerate(text):
        if char not in "{[":
            continue
        stack = [char]
        in_string = False
        escape = False
        for index in range(start + 1, len(text)):
            current = text[index]
            if in_string:
                if escape:
                    escape = False
                elif current == "\\":
                    escape = True
                elif current == '"':
                    in_string = False
                continue
            if current == '"':
                in_string = True
            elif current in "{[":
                stack.append(current)
            elif current in "}]":
                opening = stack.pop()
                if (opening, current) not in {("{", "}"), ("[", "]")}:
                    break
                if not stack:
                    yield text[start : index + 1]
                    break


def flatten_json(objects: Iterable[Any]) -> Iterable[tuple[str, Any]]:
    def walk(value: Any, key: str = "") -> Iterable[tuple[str, Any]]:
        if isinstance(value, dict):
            if key:
                yield key, value
            for child_key, child_value in value.items():
                child_path = f"{key}.{child_key}" if key else str(child_key)
                yield from walk(child_value, child_path)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child, key)
        else:
            yield key, value

    for obj in objects:
        yield from walk(obj)


PRICE_KEYS = {"price", "listprice", "currentprice", "askingprice", "internetprice"}
MAKE_KEYS = {"make", "vehiclemake", "brand", "brandname", "manufacturer", "manufacturername"}
MODEL_KEYS = {"model", "vehiclemodel"}
YEAR_KEYS = {"year", "modelyear", "vehiclemodeldate", "productiondate"}
TRIM_KEYS = {"trim", "trimlevel", "vehicletrim"}
FUEL_KEYS = {"fuel", "fueltype", "vehicletypefuel"}
EXTERIOR_KEYS = {"exterior", "exteriorcolor", "exteriorcolour"}
INTERIOR_KEYS = {"interior", "interiorcolor", "interiorcolour"}
MILES_KEYS = {"miles", "mileage", "odometer", "odometerreading", "mileagevalue"}
CITY_KEYS = {"city", "addresslocality", "dealer_city", "dealercity"}
STATE_KEYS = {"state", "addressregion", "dealer_state", "dealerstate"}


def find_value(flattened: list[tuple[str, Any]], keys: set[str]) -> Any:
    normalized_keys = {normalize_key(key) for key in keys}
    for key, value in flattened:
        terminal_key = key.rsplit(".", 1)[-1]
        if (
            normalize_key(key) in normalized_keys
            or normalize_key(terminal_key) in normalized_keys
        ) and present(value):
            return value
    return ""


def normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def present(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def clean(value: Any) -> str:
    if isinstance(value, dict):
        for nested_key in ("name", "value", "displayName"):
            if present(value.get(nested_key)):
                return clean(value[nested_key])
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return html.unescape(str(value)).strip() if present(value) else ""


def clean_color(value: Any) -> str:
    color = clean(value)
    return re.sub(r"\s+(exterior|interior)$", "", color, flags=re.IGNORECASE)


def format_price(value: Any) -> str:
    if not present(value):
        return ""
    if isinstance(value, str) and "$" in value:
        return value.strip()
    number = parse_number(value)
    return f"${number:,.0f}" if number is not None else clean(value)


def regex_price(text: str) -> str:
    match = re.search(r"\$[0-9][0-9,]*", text)
    return match.group(0) if match else ""


def format_number(value: Any) -> str:
    number = parse_number(value)
    if number is not None:
        return f"{number:,.0f}"
    return clean(value)


def format_year(value: Any) -> str:
    match = re.search(r"(19|20)\d{2}", clean(value))
    return match.group(0) if match else ""


def parse_number(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", clean(value))
    return float(match.group(0).replace(",", "")) if match else None


def format_mpg(flattened: list[tuple[str, Any]]) -> str:
    city = find_first_matching_key(flattened, ("city", "mpg")) or find_first_matching_key(
        flattened, ("city", "fuel", "economy")
    )
    highway = find_first_matching_key(flattened, ("highway", "mpg")) or find_first_matching_key(
        flattened, ("highway", "fuel", "economy")
    )
    if city and highway:
        city_num = format_number(city)
        highway_num = format_number(highway)
        if city_num and highway_num:
            return f"{city_num}/{highway_num}"

    mpg = find_first_matching_key(flattened, ("mpg",))
    return clean(mpg)


def find_first_matching_key(flattened: list[tuple[str, Any]], parts: tuple[str, ...]) -> Any:
    for key, value in flattened:
        normalized = normalize_key(key)
        if all(part in normalized for part in parts) and present(value):
            return value
    return ""


def certified_value(flattened: list[tuple[str, Any]], text: str) -> str:
    if re.search(r"Subaru\s+Certified\s+Pre-Owned", text, flags=re.IGNORECASE):
        return "Yes"

    for key, value in flattened:
        normalized = normalize_key(key)
        if any(marker in normalized for marker in ("certified", "certifiedpreowned", "cpo")):
            if isinstance(value, bool):
                return "Yes" if value else "No"
            cleaned = clean(value).lower()
            if cleaned in {"true", "yes", "certified", "subaru certified pre-owned"}:
                return "Yes"
            if cleaned in {"false", "no"}:
                return "No"
    return "No"


def format_location(flattened: list[tuple[str, Any]]) -> str:
    city = clean(find_value(flattened, CITY_KEYS))
    state = clean(find_value(flattened, STATE_KEYS))
    if city and state:
        return f"{city}, {state}"
    location = find_first_matching_key(flattened, ("location",))
    if isinstance(location, dict):
        city = clean(location.get("city") or location.get("addressLocality"))
        state = clean(location.get("state") or location.get("addressRegion"))
        if city and state:
            return f"{city}, {state}"
    return clean(location)


def fill_identity_from_title(row: dict[str, str], text: str) -> None:
    if row["Year"] and row["Make"] and row["Model"]:
        return

    match = re.search(
        r"\b((?:19|20)\d{2})\s+([A-Z][A-Za-z-]+)\s+([A-Z][A-Za-z0-9-]+)(?:\s+([A-Z][A-Za-z0-9 -]+?))?(?:\s+\$| for Sale|\s+-|\s+\|)",
        text,
    )
    if not match:
        return

    row["Year"] = row["Year"] or match.group(1)
    row["Make"] = row["Make"] or match.group(2)
    row["Model"] = row["Model"] or match.group(3)
    row["Trim"] = row["Trim"] or clean(match.group(4) or "")
