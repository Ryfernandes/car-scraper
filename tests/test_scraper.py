from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carfax_scraper.csv_store import append_if_new
from carfax_scraper.scraper import is_bot_protection, parse_vehicle_page


class ScraperTests(unittest.TestCase):
    def test_parse_vehicle_page_from_embedded_json(self) -> None:
        payload = {
            "props": {
                "pageProps": {
                    "vehicle": {
                        "price": 26694,
                        "make": "Subaru",
                        "model": "Forester",
                        "year": 2023,
                        "trim": "Limited",
                        "fuelType": "Gasoline",
                        "exteriorColor": "Gray",
                        "interiorColor": "Black",
                        "mileage": 38285,
                        "cityMpg": 26,
                        "highwayMpg": 33,
                        "certified": False,
                    },
                    "dealer": {"city": "Wallingford", "state": "CT"},
                }
            }
        }
        page = f"""
        <html>
          <head><title>2023 Subaru Forester Limited for Sale</title></head>
          <body>
            <script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script>
          </body>
        </html>
        """

        row = parse_vehicle_page(page, "https://www.carfax.com/vehicle/JF2SKANC1PH492689?partner=foo")

        self.assertEqual(row["Price"], "$26,694")
        self.assertEqual(row["Make"], "Subaru")
        self.assertEqual(row["Model"], "Forester")
        self.assertEqual(row["Year"], "2023")
        self.assertEqual(row["Trim"], "Limited")
        self.assertEqual(row["Fuel Type"], "Gasoline")
        self.assertEqual(row["Exterior"], "Gray")
        self.assertEqual(row["Interior"], "Black")
        self.assertEqual(row["Miles"], "38,285")
        self.assertEqual(row["MPG"], "26/33")
        self.assertEqual(row["Subaru Certified Pre-Owned?"], "No")
        self.assertEqual(row["Link"], "https://www.carfax.com/vehicle/JF2SKANC1PH492689")
        self.assertEqual(row["Location"], "Wallingford, CT")

    def test_append_if_new_dedupes_by_link(self) -> None:
        row = {
            "Price": "$26,694",
            "Make": "Subaru",
            "Model": "Forester",
            "Year": "2023",
            "Trim": "Limited",
            "Fuel Type": "Gasoline",
            "Exterior": "Gray",
            "Interior": "Black",
            "Miles": "38,285",
            "MPG": "26/33",
            "Subaru Certified Pre-Owned?": "No",
            "Link": "https://www.carfax.com/vehicle/JF2SKANC1PH492689",
            "Location": "Wallingford, CT",
        }

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "cars.csv"
            self.assertTrue(append_if_new(row, output))
            self.assertFalse(append_if_new(row, output))

            with output.open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Link"], row["Link"])

    def test_bot_protection_detection(self) -> None:
        self.assertTrue(is_bot_protection("Please enable JS and disable any ad blocker"))
        self.assertTrue(is_bot_protection('<script src="https://ct.captcha-delivery.com/c.js"></script>'))
        self.assertFalse(is_bot_protection("<html><body>Vehicle</body></html>"))
