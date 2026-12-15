# Books to Scrape — Easy Book Data Collector

This tool automatically collects information about **100 books** (title, price, category, star rating, stock count, UPC code, and book link) from the practice bookstore website **[Books to Scrape](http://books.toscrape.com/)**. It saves everything into an **Excel-ready spreadsheet (`CSV`)** and a **`JSON` file**, and downloads the cover pictures for the **10 highest-rated books**.

Even if your internet disconnects or you close the window halfway through, you will **not** lose your progress or get duplicate books—just run the same command again and it picks up right where it left off.

---

## Target Source

- **Website:** `http://books.toscrape.com/`
- **Why this site?** It is a public practice website specifically made for learning and testing web scrapers safely.
- **How it browses:** It reads the **"Next"** button on each page dynamically (just like a human clicking "Next") across 5 pages (`100` books total) and waits `1.0` to `2.5` seconds between clicks to stay polite.

---

## Before You Start (Dependencies)

You only need **Python 3.10 or newer** installed on your computer.

- **Don't have Python yet?**
  1. Go to [python.org/downloads](https://www.python.org/downloads/) and download Python.
  2. **Important (Windows users):** When installing, check the box at the bottom that says **"Add Python to PATH"** before clicking *Install Now*.
- **Required Python packages** (installed automatically in Step 4 below from `requirements.txt`):
  - `requests` (downloads web pages and images)
  - `beautifulsoup4` (reads book details from HTML pages)

---

## Step-by-Step Instructions (Copy & Paste)

### Step 1: Download the Project

Choose **one** of these easy ways:

- **Option A — Download ZIP (Easiest, no Git needed):**
  1. Open [github.com/syedsaeedalsefat-max/Projet-06](https://github.com/syedsaeedalsefat-max/Projet-06).
  2. Click the green **`<> Code`** button, then click **Download ZIP**.
  3. Unzip (extract) the downloaded folder anywhere on your computer (for example, your Desktop).
  4. Open the extracted `Projet-06-main` folder.

- **Option B — Using Git in Command Prompt / Terminal:**
  ```bash
  git clone https://github.com/syedsaeedalsefat-max/Projet-06.git
  cd Projet-06
  ```

---

### Step 2: Open Command Prompt or Terminal in That Folder

- **On Windows:**
  1. Open the project folder in File Explorer.
  2. Click the address bar at the top (where the folder path is shown), type `cmd`, and press **Enter**.
  *(A black Command Prompt window will open already inside that folder!)*
- **On Mac:**
  1. Right-click the project folder (or hold `Control` + click).
  2. Click **Services** → **New Terminal at Folder**.

---

### Step 3: Set Up a Clean Python Workspace

Copy and paste the command for your system and press **Enter**:

- **Windows (Command Prompt `cmd`):**
  ```cmd
  python -m venv .venv
  .venv\Scripts\activate.bat
  ```

- **Windows (PowerShell):**
  ```powershell
  python -m venv .venv
  .venv\Scripts\Activate.ps1
  ```

- **Mac / Linux (Terminal):**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  ```

*(When it works, you will see `(.venv)` at the start of the line in your terminal.)*

---

### Step 4: Install the Required Packages

Copy and paste this command and press **Enter**:

```bash
pip install -r requirements.txt
```

*(Wait a few seconds until it finishes installing `requests` and `beautifulsoup4`.)*

---

### Step 5: Run the Scraper

Copy and paste this command and press **Enter**:

```bash
python core/scraper.py
```

*(On Mac/Linux, if `python` doesn't work, use `python3 core/scraper.py`.)*

**What happens next (Interactive Menu):**
1. The scraper shows a simple menu asking **which website you want to scrape**:
   - `[1] Books to Scrape (http://books.toscrape.com/)` *(default — 100 books + top 10 covers)*
   - `[2] Quotes to Scrape (http://quotes.toscrape.com/)` *(quotes & author bios)*
   - `[3] Other permitted website` *(type any website name or URL — automatically checks `robots.txt` first)*
2. Next, it asks **how you want to run**:
   - `[1] Start / Resume automatically` *(picks up from your saved progress)*
   - `[2] Quick test run` *(1 page, 5 items)*
   - `[3] Fresh start` *(clears old progress and starts from Page 1)*
   - `[4] Custom options` *(choose your own page and item limits)*
3. While it runs, you will see live progress like `[1/100] Scraped 'A Light in the Attic'...`. Because it waits `1.0–2.5` seconds between each request to stay polite, collecting 100 books takes about **3 to 4 minutes**.
4. **Pause anytime:** Press `Ctrl + C` while it is running to pause and choose `[1] Resume scraping now` or `[2] Save & Exit`.
5. When finished, a summary report appears showing total items, average price, cheapest/most expensive books, and category totals.

---

## Where Are My Saved Files?

After the run finishes, open these folders inside your project folder:

- **`output/books.csv`** — Open directly in **Microsoft Excel** or **Google Sheets** to view all 100 books in a neat table (including a `local_image_path` column for the top 10 books).
- **`output/books.json`** — The same 100 books in JSON format for apps or scripts.
- **`media/`** — Contains the `.jpg` cover pictures for the **top 10 highest-rated books**.

---

## What If It Stops Halfway? (Checkpoint Recovery)

You don't need to worry if your Wi-Fi disconnects, your laptop goes to sleep, or you press `Ctrl + C` to pause:

1. After every single book is saved, the scraper automatically writes a "bookmark" file called **`scraper_state.json`**.
2. This file remembers:
   - Which catalog pages are already finished.
   - Which page was currently in progress.
   - The unique `item_id` (a deterministic SHA-256 code created from each book's URL) for every book already saved.
3. **To continue from where you stopped**, just run the exact same command again:
   ```bash
   python core/scraper.py
   ```
   It reads `scraper_state.json`, jumps straight back to the unfinished page, skips any books you already collected, and finishes without creating duplicates.
4. **Want to erase everything and start over from Page 1?** Run:
   ```bash
   python core/scraper.py --reset
   ```

---

## Handy Extra Commands

| What you want to do | Command to copy & paste |
| :--- | :--- |
| Do a quick 5-book test first (~15 seconds) | `python core/scraper.py --max-pages 1 --target-records 5 --top-covers 2 --reset` |
| Run the full 100-book scrape from scratch | `python core/scraper.py --reset` |
| Resume an interrupted scrape | `python core/scraper.py` |
| Run the built-in self-tests (no internet needed) | `python -m unittest discover -s tests -v` |

---

## Quick Troubleshooting

- **`'python' is not recognized as an internal or external command` (Windows):**  
  Try `py core/scraper.py` instead of `python core/scraper.py`, or reinstall Python from [python.org/downloads](https://www.python.org/downloads/) and make sure **"Add Python to PATH"** is checked.
- **`No module named 'requests'` or `'bs4'`:**  
  Make sure you activated your `.venv` (Step 3) and ran `pip install -r requirements.txt` (Step 4).
- **PowerShell says running scripts is disabled when activating `.venv`:**  
  Use Windows **Command Prompt (`cmd`)** instead (Step 2) and run `.venv\Scripts\activate.bat`.

---

## Project Files Overview

```text
├── core/
│   ├── scraper.py        # Main program you run + interactive menu & pause handler
│   ├── interactive.py    # Website picker & options menu shown when running
│   ├── site_scrapers.py  # Quotes to Scrape & custom permitted URL scrapers (+ robots.txt check)
│   ├── http_client.py    # Handles web requests, polite delays, and automatic retries
│   ├── parser.py         # Finds "Next" page links and reads book details from HTML
│   ├── validator.py      # Creates unique SHA-256 book IDs and checks for bad data
│   ├── checkpoint.py     # Saves your bookmark (scraper_state.json) safely
│   └── analytics.py      # Creates CSV/JSON files, downloads top-10 covers, prints summary
├── tests/
│   └── test_scraper.py   # Automated unit & integration tests
├── output/               # Saved CSV and JSON datasets
├── media/                # Downloaded .jpg cover images for the top 10 highest-rated books
├── main.py               # Alternative shortcut to run the scraper
├── requirements.txt      # List of required Python libraries
└── scraper_state.json    # Checkpoint file for automatic resume
```
