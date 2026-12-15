"""Interactive terminal menu for choosing the target website, run options, and live controls."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse


@dataclass(frozen=True)
class WebsitePreset:
    key: str
    site_type: str
    name: str
    url: str
    description: str
    default_pages: int
    default_records: int


WEBSITE_PRESETS: tuple[WebsitePreset, ...] = (
    WebsitePreset(
        key="1",
        site_type="books",
        name="Books to Scrape",
        url="http://books.toscrape.com/",
        description="Collects up to 100 books across 5 pages + top 10 cover images",
        default_pages=5,
        default_records=100,
    ),
    WebsitePreset(
        key="2",
        site_type="quotes",
        name="Quotes to Scrape",
        url="http://quotes.toscrape.com/",
        description="Collects up to 50 quotes & author bios across 5 pages",
        default_pages=5,
        default_records=50,
    ),
)


def normalize_user_url(raw_url: str) -> str:
    """Ensure a user-entered website URL has an http/https scheme."""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if not parsed.scheme:
        return f"http://{cleaned}"
    return cleaned


def resolve_website_choice(raw_choice: str) -> tuple[str, str]:
    """Resolve a user menu choice, website name, or URL into (site_type, start_url)."""
    text = raw_choice.strip()
    lowered = text.lower()

    if not text or lowered in ("1", "01", "books", "book", "books to scrape", "books.toscrape.com"):
        return "books", "http://books.toscrape.com/"

    if lowered in ("2", "02", "quotes", "quote", "quotes to scrape", "quotes.toscrape.com"):
        return "quotes", "http://quotes.toscrape.com/"

    if lowered in ("3", "03", "custom", "other"):
        return "custom_prompt", ""

    url = normalize_user_url(text)
    host = urlparse(url).netloc.lower()
    if "books.toscrape.com" in host:
        return "books", url
    if "quotes.toscrape.com" in host:
        return "quotes", url
    return "generic", url


def check_live_option_keypress() -> Optional[str]:
    """Non-blocking check on Windows for 'o' or 'p' keypress while scraping is running."""
    if sys.platform != "win32":
        return None
    try:
        import msvcrt

        if msvcrt.kbhit():
            ch = msvcrt.getwch().lower()
            if ch in ("o", "p"):
                return ch
    except Exception:
        return None
    return None


def _prompt_int(
    prompt: str,
    default: int,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> int:
    while True:
        raw = input_fn(f"{prompt} [default: {default}]: ").strip()
        if not raw:
            return default
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
        output_fn("Please enter a positive whole number.")


def _inspect_checkpoint_status(state_path: Path, target_records: int, max_pages: int) -> tuple[str, int, int]:
    """Return ('none' | 'partial' | 'complete', saved_items, completed_pages)."""
    if not state_path.exists():
        return "none", 0, 0
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        items = len(data.get("scraped_item_ids") or [])
        pages = len(data.get("completed_pages") or [])
        if items >= target_records or pages >= max_pages:
            return "complete", items, pages
        if items > 0 or pages > 0:
            return "partial", items, pages
    except (OSError, json.JSONDecodeError, TypeError):
        pass
    return "none", 0, 0


def prompt_main_action(
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> tuple[str, str]:
    """Show the website selection & main menu immediately when the program starts.

    Returns (action, raw_site_input).
    """
    output_fn("")
    output_fn("=" * 64)
    output_fn("WEB SCRAPER — WHICH WEBSITE DO YOU WANT TO SCRAPE?")
    output_fn("=" * 64)
    for preset in WEBSITE_PRESETS:
        output_fn(f"  [{preset.key}] {preset.name} ({preset.url})")
        output_fn(f"      -> {preset.description}")
    output_fn("  [3] Custom Website (enter your own permitted URL)")
    output_fn("  [4] View Saved Data Summary (no internet needed)")
    output_fn("  [5] Clear Saved Progress (Reset Checkpoint)")
    output_fn("  [6] Exit")
    output_fn("=" * 64)

    while True:
        raw = input_fn("Enter option (1-6) or website name/URL: ").strip()
        lowered = raw.lower()
        if not raw:
            output_fn("Please choose 1, 2, 3, 4, 5, or 6.")
            continue
        if lowered in ("4", "04", "summary"):
            return "summary", ""
        if lowered in ("5", "05", "reset"):
            return "reset", ""
        if lowered in ("6", "06", "exit", "quit", "q"):
            return "exit", ""
        if lowered in ("test", "tests"):
            return "test", ""
        return "scrape", raw


def prompt_user_options(
    raw_site_choice: Optional[str] = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    state_path: Path = Path("scraper_state.json"),
) -> dict[str, object]:
    """Prompt for website (if not already picked) and run options."""
    if raw_site_choice is None:
        output_fn("")
        output_fn("Which website data do you want to scrape?")
        for preset in WEBSITE_PRESETS:
            output_fn(f"  [{preset.key}] {preset.name} ({preset.url})")
        output_fn("  [3] Other permitted website (enter website name or URL)")
        raw_site_choice = input_fn("Enter option (1-3) or website name/URL [default: 1]: ")

    site_type, start_url = resolve_website_choice(raw_site_choice)

    if site_type == "custom_prompt":
        while True:
            raw_url = input_fn("Enter the permitted website URL (e.g. http://books.toscrape.com/): ").strip()
            if not raw_url:
                output_fn("URL cannot be empty. Please enter a website URL.")
                continue
            site_type, start_url = resolve_website_choice(raw_url)
            if site_type != "custom_prompt" and urlparse(start_url).netloc:
                break
            output_fn("Invalid URL. Example: http://books.toscrape.com/")

    default_pages = 5
    default_records = 100 if site_type == "books" else (50 if site_type == "quotes" else 20)
    top_covers = 10 if site_type == "books" else 0
    reset = False
    max_pages = default_pages
    target_records = default_records

    effective_state_path = (
        state_path
        if site_type == "books"
        else Path("scraper_state_quotes.json" if site_type == "quotes" else "scraper_state_custom.json")
    )
    status, saved_items, saved_pages = _inspect_checkpoint_status(
        effective_state_path,
        target_records=default_records,
        max_pages=default_pages,
    )

    output_fn("")
    output_fn(f"Selected Website : {start_url} ({site_type})")

    if status == "complete":
        output_fn(f"Notice: Already found {saved_items} saved records ({saved_pages} pages completed).")
        output_fn("")
        output_fn("What would you like to do?")
        output_fn("  [1] Re-scrape fresh from Page 1 (recommended to watch live scrape)")
        output_fn("  [2] Quick test run (1 page, 5 items)")
        output_fn("  [3] View saved summary only (do not re-scrape)")
        output_fn("  [4] Custom options (choose pages and items)")
        output_fn("  [5] Back to Main Menu")
        mode = input_fn("Choose option (1-5) [default: 1]: ").strip() or "1"

        if mode == "5":
            return {"cancelled": True}
        if mode == "1":
            reset = True
        elif mode == "2":
            reset = True
            max_pages = 1
            target_records = 5
            top_covers = 2 if site_type == "books" else 0
        elif mode == "3":
            reset = False
        elif mode == "4":
            max_pages = _prompt_int("How many catalog pages to scrape?", default_pages, input_fn, output_fn)
            target_records = _prompt_int("Maximum items/records to collect?", default_records, input_fn, output_fn)
            if site_type == "books":
                top_covers = _prompt_int("Top-rated book cover images to download?", 10, input_fn, output_fn)
            fresh = input_fn("Start fresh from Page 1? (Y/n): ").strip().lower()
            reset = fresh not in ("n", "no")
    elif status == "partial":
        output_fn(f"Saved progress found: {saved_items} records ({saved_pages} pages completed).")
        output_fn("")
        output_fn("What would you like to do?")
        output_fn("  [1] Resume from where it stopped")
        output_fn("  [2] Start fresh from Page 1")
        output_fn("  [3] Quick test run (1 page, 5 items)")
        output_fn("  [4] Back to Main Menu")
        mode = input_fn("Choose option (1-4) [default: 1]: ").strip() or "1"

        if mode == "4":
            return {"cancelled": True}
        if mode == "2":
            reset = True
        elif mode == "3":
            reset = True
            max_pages = 1
            target_records = 5
            top_covers = 2 if site_type == "books" else 0
    else:
        output_fn("")
        output_fn("Choose how to run:")
        output_fn(f"  [1] Full scrape ({default_pages} pages / up to {default_records} items)")
        output_fn("  [2] Quick test run (1 page / 5 items)")
        output_fn("  [3] Custom options (choose pages and items)")
        output_fn("  [4] Back to Main Menu")
        mode = input_fn("Choose option (1-4) [default: 1]: ").strip() or "1"

        if mode == "4":
            return {"cancelled": True}
        if mode == "2":
            reset = True
            max_pages = 1
            target_records = 5
            top_covers = 2 if site_type == "books" else 0
        elif mode == "3":
            max_pages = _prompt_int("How many catalog pages to scrape?", default_pages, input_fn, output_fn)
            target_records = _prompt_int("Maximum items/records to collect?", default_records, input_fn, output_fn)
            if site_type == "books":
                top_covers = _prompt_int("Top-rated book cover images to download?", 10, input_fn, output_fn)

    output_fn("")
    output_fn("-" * 64)
    output_fn("LIVE CONTROLS WHILE RUNNING:")
    output_fn("  * Press 'O' (or 'P') anytime to open Running Options.")
    output_fn("  * Press Ctrl+C anytime to Pause / Switch Website / Save & Exit.")
    output_fn("-" * 64)
    output_fn("")

    return {
        "cancelled": False,
        "site_type": site_type,
        "start_url": start_url,
        "max_pages": max_pages,
        "target_records": target_records,
        "top_covers": top_covers,
        "reset": reset,
    }


def prompt_pause_action(
    saved_count: int,
    state_path: str,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> str:
    """Ask the user what to do when they pause or open options while the scraper is running."""
    output_fn("")
    output_fn("=" * 64)
    output_fn(f"RUNNING OPTIONS — {saved_count} records saved in {state_path}")
    output_fn("=" * 64)
    output_fn("  [1] Continue scraping")
    output_fn("  [2] Stop & return to Website Menu (progress is saved)")
    output_fn("  [3] Save & Exit program")
    choice = input_fn("Choose an option (1-3) [default: 1]: ").strip() or "1"
    if choice == "2":
        return "menu"
    if choice == "3":
        return "exit"
    return "resume"
