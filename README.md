# TOKEN2049 (Luma) Event Scraper

This project scrapes events from `https://luma.com/token2049` and exports them as JSON/CSV.

- Target page: [`https://luma.com/token2049`](https://luma.com/token2049)
- Rendering: Playwright (Chromium)
- Parsing: BeautifulSoup (lxml)
- CLI: Click

## Setup

1) Create and activate a virtual environment (recommended)

```bash
python -m venv .venv
# Windows PowerShell
. .venv/Scripts/Activate.ps1
```

2) Install dependencies

```bash
pip install -r requirements.txt
python -m playwright install
```

## Usage

Scrape and print JSON to stdout:

```bash
python -m luma_token2049_scraper.cli scrape
```

Write CSV to a file:

```bash
python -m luma_token2049_scraper.cli scrape --format csv --output events.csv
```

Common options:

- `--url` (default: `https://luma.com/token2049`)
- `--format` one of `json`, `jsonl`, `csv` (default: `json`)
- `--output` path or `-` for stdout (default: `-`)
- `--headless/--no-headless` (default: `--headless`)
- `--timeout` page load timeout seconds (default: 60)
- `--max-scrolls` max scroll iterations for infinite lists (default: 40)

Examples:

```bash
# Save JSON
python -m luma_token2049_scraper.cli scrape --output events.json

# Save JSONL
python -m luma_token2049_scraper.cli scrape --format jsonl --output events.jsonl

# Run non-headless for debugging
python -m luma_token2049_scraper.cli scrape --no-headless
```

## Output schema

Each event includes best-effort fields parsed from the page:

- `title` (string)
- `organizers` (list of strings)
- `location` (string|null)
- `status` (string|null) e.g., "Sold Out", "Waitlist"
- `price_text` (string|null) e.g., "$49", "Free"
- `attendees_count` (int|null) e.g., 693
- `cover_image_alt` (string|null)
- `cover_image_url` (string|null)
- `url` (string|null) event detail URL

## Notes

- This scraper relies on DOM heuristics that may change. If parsing breaks, re-run with `--no-headless` to inspect elements, then adjust selectors in `parser.py`.
- Source site referenced: [`https://luma.com/token2049`](https://luma.com/token2049)
