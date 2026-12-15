# Books to Scrape — Simple Interactive Web Scraper

A fault-tolerant Python scraper that collects **100 books** across 5 dynamically paginated pages from **[Books to Scrape](http://books.toscrape.com/)** (and also supports Quotes to Scrape or other permitted websites), saves **CSV/JSON** files, downloads the **top 10 cover images**, and resumes automatically if interrupted.

---

## Easiest Way to Run (1 Command — Automatic Setup)

Make sure **Python 3.10+** is installed ([python.org/downloads](https://www.python.org/downloads/) — on Windows, check **"Add Python to PATH"**).  
Download or clone this folder, open Command Prompt / Terminal inside it, and run **one command**:

- **Windows:**
  ```cmd
  run.bat
  ```
  *(Or simply double-click `run.bat` in File Explorer.)*

- **Mac / Linux:**
  ```bash
  bash run.sh
  ```

`run.bat` / `run.sh` automatically sets up the Python environment, installs dependencies (`requests`, `beautifulsoup4`), and opens the **Main Menu**—you do **not** need to type any more commands.

---

## What Happens Inside the App (Interactive Menu)

Once opened, the app stays in a menu so you can do multiple tasks just by typing a number (`1`–`5`):

1. **Scrape a Website** — Pick **Books to Scrape**, **Quotes to Scrape**, or enter any permitted website URL, then choose *Auto-Resume*, *Quick Test*, *Fresh Start*, or *Custom Pages*.
2. **View Saved Data Summary** — See total books, average price, cheapest/most expensive books, and category totals (works offline).
3. **Clear Saved Progress** — Reset `scraper_state.json` if you want to start fresh from Page 1.
4. **Run Self-Tests** — Verify everything works properly.
5. **Exit** — Close the program.

*(After any task finishes, press **Enter** to return to the menu and pick another action without re-running anything.)*

---

## Which Command Should I Choose? (Quick Guide)

| Your Situation | Command to Use | Why |
| :--- | :--- | :--- |
| **First time / Non-technical user (Windows)** | `run.bat` | Installs everything and opens the menu in one step. |
| **First time / Non-technical user (Mac/Linux)** | `bash run.sh` | Same one-step setup and menu on Mac/Linux. |
| **Already installed Python packages** | `python main.py` | Opens the interactive menu right away. |
| **Run directly without menu (auto-resume)** | `python core/scraper.py --no-interactive` | Runs the 100-book scrape straight from CLI. |
| **Start completely over from Page 1** | `python core/scraper.py --reset` | Deletes old progress and scrapes fresh. |
| **Run automated tests** | `python -m unittest discover -s tests -v` | Checks retries, parsing, and resume logic offline. |

*(Manual install if needed: `pip install -r requirements.txt` — dependencies are `requests` and `beautifulsoup4`.)*

---

## Target Source, Outputs & Checkpoint Recovery

- **Target Source:** `http://books.toscrape.com/` (a permitted practice bookstore). It navigates using the DOM **"next"** button link (no hardcoded page URLs), pauses `1.0–2.5s` randomly between requests, and retries errors (`429`, `500–504`, timeouts) up to `3` times.
- **Checkpoint Recovery (`scraper_state.json`):** Progress (completed pages, current unfinished page, and deterministic SHA-256 `item_id` hashes) is saved atomically after every item. If interrupted (`Ctrl + C` or Wi-Fi drop), running the scraper again resumes from the exact unfinished page with **zero duplicate records**.
- **Saved Results:** `output/books.csv` (Excel-ready), `output/books.json`, and `media/` (top 10 highest-rated `.jpg` book covers linked in the CSV).

---

## Project Structure

- `run.bat` / `run.sh` — One-step setup & launcher scripts
- `main.py` / `core/scraper.py` — Main scraper, menu loop, and CLI
- `core/interactive.py` — Interactive website & options menu
- `core/http_client.py` — Headers, jitter delays, and exponential backoff retries
- `core/parser.py` & `core/validator.py` — Two-stage HTML parsing, SHA-256 `item_id`, and schema validation
- `core/checkpoint.py` & `core/analytics.py` — Atomic checkpointing, CSV/JSON export, cover downloads, and summary
- `core/site_scrapers.py` — Quotes to Scrape & custom permitted URL scrapers (`robots.txt` checked)
- `tests/test_scraper.py` — Unit and integration test suite
