# Books to Scrape — Interactive & Fault-Tolerant Web Scraper

A resilient, checkpoint-enabled Python web scraper that collects **100 unique books** across 5 dynamically paginated catalog pages from **[Books to Scrape](http://books.toscrape.com/)** (plus optional support for Quotes to Scrape or custom permitted URLs), saves **CSV/JSON** datasets, downloads cover images for the **top 10 highest-rated books**, and resumes automatically after interruptions.

---

## Target Source & Dependencies

- **Target Source:** `http://books.toscrape.com/` (a permitted scraping sandbox). Navigation uses the DOM **"next"** button link (no hardcoded page URLs), with `1.0–2.5s` jitter delays and exponential backoff retries (`max_retries=3`) on `429`, `500–504`, timeouts, and `RequestException`.
- **Python Version:** Python 3.10+ ([python.org/downloads](https://www.python.org/downloads/) — on Windows, check **"Add Python to PATH"**).
- **Dependencies** (`requirements.txt`):
  - `requests>=2.31.0`
  - `beautifulsoup4>=4.12.0`

---

## Installation & Setup

First, download or clone the repository and open a terminal inside the project folder:

```bash
git clone https://github.com/syedsaeedalsefat-max/Projet-06.git
cd Projet-06
```

### Option A: One-Step Launcher (Automatic Setup)

- **Windows:** Run `run.bat` (or double-click `run.bat`).
- **Mac / Linux:** Run `bash run.sh`.

This automatically creates `.venv`, installs `requirements.txt`, and opens the Interactive Main Menu.

### Option B: Manual Setup (Step-by-Step)

1. **Create a virtual environment:**
   ```bash
   python -m venv .venv
   ```
   *(Use `python3 -m venv .venv` on Mac/Linux if needed.)*

2. **Activate the virtual environment:**
   - **Windows (Command Prompt `cmd`):** `.venv\Scripts\activate.bat`
   - **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
   - **Mac / Linux:** `source .venv/bin/activate`

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Start the interactive scraper:**
   ```bash
   python main.py
   ```
   *(Or `python core/scraper.py`.)*

---

## Which Command Should I Choose?

| What you want to do | Command | Notes |
| :--- | :--- | :--- |
| **Auto setup + open menu (Windows)** | `run.bat` | Best for first-time Windows users |
| **Auto setup + open menu (Mac/Linux)** | `bash run.sh` | Best for first-time Mac/Linux users |
| **Open the interactive menu manually** | `python main.py` | After manual `.venv` + `pip install` |
| **Run Books scrape directly (no menu)** | `python core/scraper.py --no-interactive` | Auto-resumes from `scraper_state.json` |
| **Start fresh from Page 1** | `python core/scraper.py --reset` | Clears old checkpoint & outputs first |
| **Quick 5-book test** | `python core/scraper.py --max-pages 1 --target-records 5 --top-covers 2 --reset` | Finishes in ~15 seconds |
| **Run unit & integration tests** | `python -m unittest discover -s tests -v` | Runs all 14 offline tests |

---

## Interactive Menu (No Re-Typing Between Tasks)

When you run `run.bat`, `bash run.sh`, or `python main.py`, it immediately asks **which website you want to scrape**:

1. **Books to Scrape (`http://books.toscrape.com/`)** — Collects up to 100 books across 5 pages + top 10 cover images.
2. **Quotes to Scrape (`http://quotes.toscrape.com/`)** — Collects quotes & author bios across 5 pages.
3. **Custom Website** — Enter any permitted URL (`robots.txt` is checked automatically).
4. **View Saved Data Summary** — Displays total records, average price, cheapest/most expensive books, and category breakdown from saved files.
5. **Clear Saved Progress** — Resets checkpoint files so the next scrape starts from Page 1.
6. **Exit** — Exits the program.

**While scraping is running:**
- Press **`O`** (or **`P`**) or **`Ctrl + C`** anytime to open live Running Options (`[1] Continue scraping`, `[2] Return to Website Menu`, `[3] Save & Exit`).

---

## Checkpoint Recovery & Outputs

- **Checkpoint File (`scraper_state.json`):** Saved atomically after every valid item, storing `completed_pages`, `current_page_url`, `next_page_url`, `scraped_item_ids`, and `image_urls`.
- **Automatic Resume & Zero Duplicates:** If stopped mid-run (`Ctrl + C` or connection loss), running the scraper again resumes directly at the unfinished page and skips any book whose deterministic 16-char SHA-256 `item_id` is already recorded.
- **Output Files:**
  - `output/books.csv` — Sanitized CSV dataset (with `local_image_path` linking the top 10 covers).
  - `output/books.json` — Validated JSON dataset.
  - `media/` — Downloaded `.jpg` cover images for the top 10 highest-rated books.

---

## Project Structure

```text
├── run.bat / run.sh      # One-step setup & launcher scripts
├── main.py               # Root CLI entry point
├── requirements.txt      # Project dependencies (requests, beautifulsoup4)
├── scraper_state.json    # Checkpoint state for crash recovery
├── core/
│   ├── scraper.py        # Two-stage orchestrator, menu loop, and CLI
│   ├── interactive.py    # Interactive main menu & website picker
│   ├── http_client.py    # Headers, jitter delays, exponential backoff retries
│   ├── parser.py         # Catalog & product detail DOM parsers
│   ├── validator.py      # Deterministic SHA-256 item_id & schema validator
│   ├── checkpoint.py     # Atomic checkpoint & record persistence
│   ├── analytics.py      # CSV/JSON export, top-10 cover downloader, summary
│   └── site_scrapers.py  # Quotes to Scrape & custom permitted URL scrapers
├── output/               # Generated CSV and JSON datasets
├── media/                # Top-10 downloaded book cover .jpg images
└── tests/
    └── test_scraper.py   # Automated unit & integration tests
```
