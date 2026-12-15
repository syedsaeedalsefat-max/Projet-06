"""Interactive terminal menu for choosing the target website and run options."""

from __future__ import annotations

from dataclasses import dataclass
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
        description="Book catalog (100 books across 5 pages + top-10 cover images)",
        default_pages=5,
        default_records=100,
    ),
    WebsitePreset(
        key="2",
        site_type="quotes",
        name="Quotes to Scrape",
        url="http://quotes.toscrape.com/",
        description="Quotes & author bios practice site (up to 50 quotes across 5 pages)",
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
    """Resolve a user menu choice, website name, or URL into (site_type, start_url).

    Returns ("custom_prompt", "") if the user selected option 3 without typing a URL yet.
    """
    text = raw_choice.strip()
    lowered = text.lower()

    if not text or lowered in ("1", "books", "book", "books to scrape", "books.toscrape.com"):
        return "books", "http://books.toscrape.com/"

    if lowered in ("2", "quotes", "quote", "quotes to scrape", "quotes.toscrape.com"):
        return "quotes", "http://quotes.toscrape.com/"

    if lowered in ("3", "custom", "other"):
        return "custom_prompt", ""

    url = normalize_user_url(text)
    host = urlparse(url).netloc.lower()
    if "books.toscrape.com" in host:
        return "books", url
    if "quotes.toscrape.com" in host:
        return "quotes", url
    return "generic", url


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


def prompt_user_options(
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> dict[str, object]:
    """Display interactive website and scraping options to the user."""
    output_fn("")
    output_fn("=" * 64)
    output_fn("FAULT-TOLERANT WEB SCRAPER — INTERACTIVE MENU")
    output_fn("=" * 64)
    output_fn("Which website data do you want to scrape?")
    output_fn("")
    for preset in WEBSITE_PRESETS:
        output_fn(f"  [{preset.key}] {preset.name} ({preset.url})")
        output_fn(f"      -> {preset.description}")
    output_fn("  [3] Other permitted website (enter website name or URL)")
    output_fn("")

    choice = input_fn("Enter option (1-3) or website name/URL [default: 1]: ")
    site_type, start_url = resolve_website_choice(choice)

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

    output_fn("")
    output_fn(f"Selected Target : {start_url} (mode: {site_type})")
    output_fn("")
    output_fn("Choose how to run:")
    output_fn("  [1] Start / Resume automatically (uses saved checkpoint if available)")
    output_fn(f"  [2] Quick test run (1 page, 5 items)")
    output_fn("  [3] Fresh start (clear old progress and start from Page 1)")
    output_fn("  [4] Custom options (choose number of pages and items)")
    output_fn("")

    mode = input_fn("Select run option (1-4) [default: 1]: ").strip() or "1"

    reset = False
    max_pages = default_pages
    target_records = default_records
    top_covers = 10 if site_type == "books" else 0

    if mode == "2":
        reset = True
        max_pages = 1
        target_records = 5
        top_covers = 2 if site_type == "books" else 0
    elif mode == "3":
        reset = True
    elif mode == "4":
        max_pages = _prompt_int("How many catalog pages to scrape?", default_pages, input_fn, output_fn)
        target_records = _prompt_int("Maximum items/records to collect?", default_records, input_fn, output_fn)
        if site_type == "books":
            top_covers = _prompt_int("Top-rated book cover images to download?", 10, input_fn, output_fn)
        fresh = input_fn("Clear previous checkpoint and start fresh? (y/N): ").strip().lower()
        reset = fresh in ("y", "yes")

    output_fn("")
    output_fn("-" * 64)
    output_fn("LIVE CONTROLS WHILE RUNNING:")
    output_fn("  * Progress saves automatically after every item.")
    output_fn("  * Press Ctrl+C anytime to pause cleanly and choose Resume or Exit.")
    output_fn("-" * 64)
    output_fn("")

    return {
        "site_type": site_type,
        "start_url": start_url,
        "max_pages": max_pages,
        "target_records": target_records,
        "top_covers": top_covers,
        "reset": reset,
    }


def prompt_main_action(
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> str:
    """Display the top-level menu so users can perform multiple operations without typing commands."""
    output_fn("")
    output_fn("=" * 64)
    output_fn("WEB SCRAPER — MAIN MENU")
    output_fn("=" * 64)
    output_fn("What would you like to do?")
    output_fn("")
    output_fn("  [1] Scrape a Website (Books, Quotes, or Custom URL)")
    output_fn("  [2] View Saved Data Summary")
    output_fn("  [3] Clear Saved Progress (Reset Checkpoint)")
    output_fn("  [4] Run Self-Tests")
    output_fn("  [5] Exit")
    output_fn("")

    while True:
        choice = input_fn("Choose an option (1-5) [default: 1]: ").strip() or "1"
        mapping = {
            "1": "scrape",
            "2": "summary",
            "3": "reset",
            "4": "test",
            "5": "exit",
            "scrape": "scrape",
            "summary": "summary",
            "reset": "reset",
            "test": "test",
            "exit": "exit",
            "quit": "exit",
            "q": "exit",
        }
        action = mapping.get(choice.lower())
        if action:
            return action
        output_fn("Please enter a number from 1 to 5.")


def prompt_pause_action(
    saved_count: int,
    state_path: str,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> str:
    """Ask the user what to do when they pause the scraper with Ctrl+C."""
    output_fn("")
    output_fn("=" * 64)
    output_fn(f"SCRAPER PAUSED — {saved_count} records safely saved in {state_path}")
    output_fn("=" * 64)
    output_fn("  [1] Resume scraping now")
    output_fn("  [2] Save & Exit (resume later by running the script again)")
    choice = input_fn("Choose an option (1-2) [default: 2]: ").strip()
    return "resume" if choice == "1" else "exit"
