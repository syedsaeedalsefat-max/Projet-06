# Fault-Tolerant Books to Scrape Web Scraper

A resilient, checkpoint-enabled Two-Stage (Master-Detail) Python web scraper targeting [Books to Scrape](http://books.toscrape.com/). Built to collect sanitized product metadata across dynamically paginated catalog pages, survive network interruptions without duplicating records, validate every item against a strict schema, and download cover images for the top-rated books.

## Target Source

- **Website:** `http://books.toscrape.com/`
- **Purpose:** Permitted scraping sandbox designed for automated data extraction practice.
- **Pagination Strategy:** Strictly dynamic DOM pagination by resolving the `li.next > a[href]` link on each catalog page (no hardcoded `page-X.html` URLs).

## Project Structure

```text
.
├── core/
│   ├── __init__.py       # Package exports
│   ├── analytics.py      # CSV/JSON export, top-10 cover downloader, console analytics
│   ├── checkpoint.py     # Atomic state & partial record persistence (scraper_state.json)
│   ├── http_client.py    # Session headers, 1.0–2.5s jitter, exponential backoff retries
│   ├── parser.py         # Master catalog & detail product DOM parsers
│   ├── scraper.py        # Two-stage BookScraper orchestrator & CLI
│   └── validator.py      # Deterministic SHA-256 item_id & strict schema validator
├── tests/
│   └── test_scraper.py   # Unit & integration tests (retries, resume, validation, bonus)
├── main.py               # Convenience CLI entry point
├── requirements.txt      # Project dependencies
└── README.md
```

## Dependencies & Installation

- **Python:** 3.10+
- **External Packages:** `requests`, `beautifulsoup4`

1. Clone the repository and enter the project directory:
   ```bash
   git clone <your-repo-url>
   cd <project-folder>
   ```

2. Create and activate a virtual environment (recommended):
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## How to Run

Run the full 5-page / 100-book scrape (plus top-10 cover downloads and console analytics):

```bash
python core/scraper.py
```

Or via the module / root entry point:

```bash
python -m core.scraper
# or
python main.py
```

### CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--start-url` | `http://books.toscrape.com/` | Starting catalog URL |
| `--max-pages` | `5` | Maximum consecutive catalog pages to traverse |
| `--target-records` | `100` | Maximum unique product records to collect |
| `--state-path` | `scraper_state.json` | Path to the checkpoint file |
| `--csv-path` | `output/books.csv` | Output CSV dataset path |
| `--json-path` | `output/books.json` | Output JSON dataset path |
| `--media-dir` | `media` | Directory for top-10 highest-rated `.jpg` cover images |
| `--top-covers` | `10` | Number of highest-rated cover images to download |
| `--reset` | `false` | Clear existing checkpoint and outputs before starting |
| `--verbose` | `false` | Enable debug-level request and jitter logs |

## Output & Extracted Schema

Validated records are exported to both `output/books.csv` and `output/books.json` with the following fields:

| Field | Type | Description |
| :--- | :--- | :--- |
| `item_id` | `str` | Deterministic 16-character SHA-256 hex digest of canonical `source_url` |
| `title` | `str` | Full book title from the product detail page |
| `upc` | `str` | UPC identifier from the product information table |
| `category` | `str` | Book category extracted from breadcrumb navigation |
| `price_gbp` | `float` | Cleaned GBP price (`£` stripped) |
| `rating_stars` | `int` | Star rating mapped to `1`–`5` |
| `stock_quantity` | `int` | Exact available count parsed from `"In stock (X available)"` |
| `in_stock` | `bool` | Stock availability flag |
| `source_url` | `str` | Canonical product detail URL |
| `local_image_path` | `str` | Local `.jpg` path in `media/` for the top 10 highest-rated books (bonus) |

## Checkpoint Recovery & Deduplication

The scraper maintains `scraper_state.json` using atomic temp-file writes (`os.replace`) so unexpected interruptions (`Ctrl+C`, network loss, process termination) never corrupt state:

1. **Incremental Persistence:** As each valid product is scraped, `output/books.json` is atomically updated first, followed by `scraper_state.json`.
2. **State Tracked:** `scraper_state.json` records `completed_pages`, `current_page_url` (the unfinished catalog page), `next_page_url` (resolved from the DOM `"next"` button), `scraped_item_ids`, `image_urls`, and `malformed_count`.
3. **Automatic Resume:** Re-running `python core/scraper.py` without `--reset` detects `scraper_state.json`, jumps straight to `current_page_url` (or `next_page_url` if the previous page finished), and skips any URL whose deterministic `item_id` is already in `scraped_item_ids`.
4. **Zero Duplicates Across Runs:** Even if run multiple times after completion, existing `item_id`s are skipped and outputs remain strictly deduplicated. Use `--reset` only when you want a clean re-scrape from page 1.

## Fault Tolerance & Politeness

- **Realistic Headers:** Every request includes `User-Agent`, `Accept-Language`, and dynamic `Referer` headers.
- **Jitter Throttling:** Sleeps a randomized `1.0` to `2.5` seconds between HTTP requests.
- **Exponential Backoff (`max_retries=3`):** Automatically retries `RequestException`, timeouts, `429` (honoring `Retry-After` when present), and `500`, `502`, `503`, `504` gateway errors.
- **Schema Validation:** Every record is verified by `core/validator.py`; malformed items are logged and skipped without crashing the pipeline.

## Running Tests

```bash
python -m unittest discover -s tests -v
```
