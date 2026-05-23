# Carfax Scraper

A small CLI for collecting vehicle details from Carfax vehicle links into an aggregated CSV.

## Usage

Run with a URL:

```bash
python scrape_carfax.py "https://www.carfax.com/vehicle/JF2SKANC1PH492689"
```

Or run interactively and paste the URL when prompted:

```bash
python scrape_carfax.py
```

To scrape multiple vehicle links, add them to `carfax_links.txt`, one URL per line, then run without a URL:

```bash
python scrape_carfax.py
```

You can also point at a different links file:

```bash
python scrape_carfax.py --links-file path/to/carfax_links.txt
```

By default, rows are appended to `carfax_cars.csv` in the current directory. Use `--output` to write somewhere else:

```bash
python scrape_carfax.py --output data/cars.csv
```

After installing the package, the `carfax-scraper` console command is also available.

If the normalized Carfax link already exists in the CSV, the CLI prints the scraped data but does not append a duplicate row.

Carfax may return bot-protection HTML to command-line fetches. The scraper detects that response and exits without writing a bad row.
