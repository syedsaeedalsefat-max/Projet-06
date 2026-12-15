"""Fault-tolerant, checkpoint-enabled Two-Stage scraper for Books to Scrape."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import unittest
from pathlib import Path
from typing import Any, Callable, Optional

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from requests import Response
from requests.exceptions import RequestException

from core.analytics import (
    compute_analytics,
    deduplicate_records,
    download_top_rated_covers,
    export_to_csv,
    export_to_json,
    print_summary,
)
from core.checkpoint import CheckpointManager, ScraperState
from core.http_client import HttpClient
from core.interactive import (
    check_live_option_keypress,
    prompt_main_action,
    prompt_pause_action,
    prompt_user_options,
    resolve_website_choice,
)
from core.parser import parse_catalog_page, parse_product_page
from core.site_scrapers import GenericSiteScraper, QuotesScraper, check_robots_allowed
from core.validator import canonicalize_url, compute_item_id, validate_record

DEFAULT_START_URL = "http://books.toscrape.com/"
DEFAULT_MAX_PAGES = 5
DEFAULT_TARGET_RECORDS = 100
DEFAULT_TOP_COVERS = 10

logger = logging.getLogger(__name__)


def _decode_response_html(response: Response) -> str:
    """Decode HTML response bytes cleanly as UTF-8 when server omits charset."""
    encoding = response.encoding
    if not encoding or encoding.lower() == "iso-8859-1":
        return response.content.decode("utf-8", errors="replace")
    return response.text


class BookScraper:
    """Two-stage (Master-Detail) fault-tolerant scraper with dynamic DOM pagination."""

    def __init__(
        self,
        start_url: str = DEFAULT_START_URL,
        max_pages: int = DEFAULT_MAX_PAGES,
        target_records: int = DEFAULT_TARGET_RECORDS,
        state_path: Path = Path("scraper_state.json"),
        csv_path: Path = Path("output/books.csv"),
        json_path: Path = Path("output/books.json"),
        media_dir: Path = Path("media"),
        top_covers: int = DEFAULT_TOP_COVERS,
        http_client: Optional[HttpClient] = None,
    ) -> None:
        self.start_url = canonicalize_url(start_url)
        self.max_pages = max_pages
        self.target_records = target_records
        self.state_path = Path(state_path)
        self.csv_path = Path(csv_path)
        self.json_path = Path(json_path)
        self.media_dir = Path(media_dir)
        self.top_covers = top_covers

        self.http_client = http_client or HttpClient(max_retries=3, jitter_range=(1.0, 2.5))
        self.checkpoint = CheckpointManager(state_path=self.state_path, records_path=self.json_path)

    def _resolve_resume_page(self, state: ScraperState) -> Optional[str]:
        """Determine which catalog page URL to process next based on checkpoint state."""
        completed = set(state.completed_pages)

        if len(completed) >= self.max_pages:
            return None

        if state.current_page_url and canonicalize_url(state.current_page_url) not in completed:
            return canonicalize_url(state.current_page_url)

        if state.next_page_url and canonicalize_url(state.next_page_url) not in completed:
            return canonicalize_url(state.next_page_url)

        if not completed:
            return self.start_url

        return None

    def run(self, reset: bool = False, interactive_pause: bool = False) -> dict[str, Any]:
        """Execute or resume the two-stage scraping pipeline and return summary analytics."""
        if reset:
            self.checkpoint.reset()
            if self.json_path.exists():
                self.json_path.unlink()
            if self.csv_path.exists():
                self.csv_path.unlink()

        while True:
            state = self.checkpoint.load_state(self.start_url)
            records = deduplicate_records(self.checkpoint.load_records())
            known_ids: set[str] = set(state.scraped_item_ids) | {r["item_id"] for r in records}

            page_url = self._resolve_resume_page(state)
            catalog_referer = state.completed_pages[-1] if state.completed_pages else self.start_url

            if page_url is None or len(records) >= self.target_records:
                logger.info(
                    "Checkpoint already complete (%d pages, %d records); skipping crawl",
                    len(state.completed_pages),
                    len(records),
                )
            else:
                logger.info(
                    "Starting crawl from %s (completed pages: %d/%d, existing records: %d/%d)",
                    page_url,
                    len(state.completed_pages),
                    self.max_pages,
                    len(records),
                    self.target_records,
                )

            try:
                while (
                    page_url is not None
                    and len(state.completed_pages) < self.max_pages
                    and len(records) < self.target_records
                ):
                    page_url = canonicalize_url(page_url)
                    if page_url in state.completed_pages:
                        page_url = canonicalize_url(state.next_page_url) if state.next_page_url else None
                        continue

                    state.current_page_url = page_url
                    self.checkpoint.save_state(state)

                    logger.info(
                        "Fetching catalog page %d/%d: %s",
                        len(state.completed_pages) + 1,
                        self.max_pages,
                        page_url,
                    )
                    catalog_response = self.http_client.get(page_url, referer=catalog_referer)
                    catalog_html = _decode_response_html(catalog_response)

                    product_urls, next_page_url = parse_catalog_page(catalog_html, page_url)
                    state.next_page_url = next_page_url
                    self.checkpoint.save_state(state)

                    logger.info(
                        "Discovered %d product links on %s (next: %s)",
                        len(product_urls),
                        page_url,
                        next_page_url,
                    )

                    for product_url in product_urls:
                        if len(records) >= self.target_records:
                            break

                        candidate_id = compute_item_id(product_url)
                        if candidate_id in known_ids:
                            logger.debug("Skipping already-scraped product %s (%s)", candidate_id, product_url)
                            continue

                        try:
                            detail_response = self.http_client.get(product_url, referer=page_url)
                            detail_html = _decode_response_html(detail_response)
                        except RequestException as exc:
                            logger.error("Failed to fetch product page %s after retries: %s", product_url, exc)
                            continue

                        record, image_url = parse_product_page(detail_html, product_url)
                        if record["item_id"] in known_ids:
                            logger.debug(
                                "Skipping duplicate canonical item %s (%s)",
                                record["item_id"],
                                record["source_url"],
                            )
                            continue

                        is_valid, errors = validate_record(record)
                        if not is_valid:
                            state.malformed_count += 1
                            logger.warning(
                                "Malformed product record skipped for %s: %s",
                                product_url,
                                "; ".join(errors),
                            )
                            self.checkpoint.save_state(state)
                            continue

                        records.append(record)
                        known_ids.add(record["item_id"])
                        if record["item_id"] not in state.scraped_item_ids:
                            state.scraped_item_ids.append(record["item_id"])
                        if image_url:
                            state.image_urls[record["item_id"]] = image_url

                        # Persist records before checkpoint state for crash-safe resumption
                        export_to_json(records, self.json_path)
                        self.checkpoint.save_state(state)

                        logger.info(
                            "[%d/%d] Scraped '%s' (£%.2f, %d★, stock=%d)",
                            len(records),
                            self.target_records,
                            record["title"],
                            record["price_gbp"],
                            record["rating_stars"],
                            record["stock_quantity"],
                        )

                        if interactive_pause and check_live_option_keypress() is not None:
                            action = prompt_pause_action(len(records), str(self.state_path))
                            if action == "menu":
                                return {"paused": True, "action": "menu", "total_records": len(records)}
                            if action == "exit":
                                raise SystemExit(0)

                    if page_url not in state.completed_pages:
                        state.completed_pages.append(page_url)

                    if len(state.completed_pages) < self.max_pages and len(records) < self.target_records:
                        state.current_page_url = next_page_url
                    else:
                        state.current_page_url = None

                    self.checkpoint.save_state(state)
                    catalog_referer = page_url
                    page_url = next_page_url

                break

            except KeyboardInterrupt:
                logger.warning(
                    "Scraper interrupted by user. Checkpoint saved to %s (%d records preserved).",
                    self.state_path,
                    len(records),
                )
                if records:
                    export_to_json(records, self.json_path)
                    export_to_csv(records, self.csv_path)
                self.checkpoint.save_state(state)

                if interactive_pause:
                    action = prompt_pause_action(len(records), str(self.state_path))
                    if action == "resume":
                        continue
                    if action == "menu":
                        return {"paused": True, "action": "menu", "total_records": len(records)}
                    raise SystemExit(0)
                raise

        records = deduplicate_records(records)
        if records and self.top_covers > 0:
            download_top_rated_covers(
                records=records,
                image_urls=state.image_urls,
                http_client=self.http_client,
                media_dir=self.media_dir,
                top_n=self.top_covers,
            )

        export_to_json(records, self.json_path)
        export_to_csv(records, self.csv_path)
        self.checkpoint.save_state(state)

        return print_summary(records)


def _configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fault-tolerant, checkpoint-enabled web scraper with interactive website selector.",
    )
    parser.add_argument("--site", choices=("auto", "books", "quotes", "generic"), default="auto", help="Scraper mode")
    parser.add_argument("--start-url", default=DEFAULT_START_URL, help="Initial catalog URL")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES, help="Max catalog pages to traverse")
    parser.add_argument("--target-records", type=int, default=DEFAULT_TARGET_RECORDS, help="Target unique records")
    parser.add_argument("--state-path", default="scraper_state.json", help="Checkpoint file path")
    parser.add_argument("--csv-path", default="output/books.csv", help="Output CSV path")
    parser.add_argument("--json-path", default="output/books.json", help="Output JSON path")
    parser.add_argument("--media-dir", default="media", help="Directory for top-rated cover images")
    parser.add_argument("--top-covers", type=int, default=DEFAULT_TOP_COVERS, help="Top rated cover images to download")
    parser.add_argument("--reset", action="store_true", help="Clear existing checkpoint and output files before running")
    parser.add_argument("-i", "--interactive", action="store_true", help="Show interactive website & options menu")
    parser.add_argument("--no-interactive", action="store_true", help="Skip interactive menu and run directly")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser


def _execute_scrape(
    site_type: str,
    start_url: str,
    max_pages: int,
    target_records: int,
    top_covers: int,
    reset: bool,
    state_path: Path = Path("scraper_state.json"),
    csv_path: Path = Path("output/books.csv"),
    json_path: Path = Path("output/books.json"),
    media_dir: Path = Path("media"),
    interactive_pause: bool = False,
) -> int:
    """Run the selected scraper mode."""
    if site_type == "quotes":
        quotes_scraper = QuotesScraper(
            start_url=start_url,
            max_pages=max_pages,
            target_records=target_records,
        )
        quotes_scraper.run(reset=reset)
        return 0

    if site_type == "generic":
        http_client = HttpClient(max_retries=3, jitter_range=(1.0, 2.5))
        allowed, reason = check_robots_allowed(start_url, http_client)
        print(f"robots.txt check: {reason}")
        if not allowed:
            logger.error("Refusing to scrape %s because robots.txt disallows access.", start_url)
            return 2
        generic_scraper = GenericSiteScraper(
            start_url=start_url,
            max_pages=max_pages,
            target_records=target_records,
            http_client=http_client,
        )
        generic_scraper.run(reset=reset)
        return 0

    scraper = BookScraper(
        start_url=start_url,
        max_pages=max_pages,
        target_records=target_records,
        state_path=state_path,
        csv_path=csv_path,
        json_path=json_path,
        media_dir=media_dir,
        top_covers=top_covers,
    )
    scraper.run(reset=reset, interactive_pause=interactive_pause)
    return 0


def _show_saved_summaries(output_fn: Callable[[str], None] = print) -> None:
    """Display summary stats for any saved JSON datasets without internet access."""
    found_any = False

    books_json = Path("output/books.json")
    if books_json.exists():
        found_any = True
        try:
            data = json.loads(books_json.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                print_summary(data)
            else:
                output_fn("output/books.json is currently empty.")
        except (OSError, json.JSONDecodeError) as exc:
            output_fn(f"Could not read output/books.json: {exc}")

    for label, path in (("Quotes", Path("output/quotes.json")), ("Custom Site", Path("output/custom_scrape.json"))):
        if path.exists():
            found_any = True
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                output_fn(f"\n[{label}] {len(data)} saved records in {path}")
            except (OSError, json.JSONDecodeError) as exc:
                output_fn(f"\n[{label}] Could not read {path}: {exc}")

    if not found_any:
        output_fn("\nNo saved datasets found yet. Choose option [1] to scrape a website first.")


def _reset_saved_progress(input_fn: Callable[[str], str] = input, output_fn: Callable[[str], None] = print) -> None:
    """Clear checkpoint files after user confirmation."""
    confirm = input_fn("Clear all saved progress checkpoints? (y/N): ").strip().lower()
    if confirm not in ("y", "yes"):
        output_fn("Reset cancelled.")
        return
    removed = 0
    for state_file in (
        Path("scraper_state.json"),
        Path("scraper_state_quotes.json"),
        Path("scraper_state_custom.json"),
    ):
        if state_file.exists():
            state_file.unlink()
            removed += 1
    output_fn(f"Cleared {removed} checkpoint file(s). Your next scrape will start fresh from Page 1.")


def run_interactive_session(
    args: argparse.Namespace,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> int:
    """Keep showing the website menu so users can pick options and run tasks continuously."""
    while True:
        try:
            action, raw_site_choice = prompt_main_action(input_fn=input_fn, output_fn=output_fn)
        except (KeyboardInterrupt, EOFError):
            output_fn("\nGoodbye!")
            return 0

        if action == "exit":
            output_fn("Goodbye!")
            return 0

        try:
            if action == "scrape":
                choices = prompt_user_options(
                    raw_site_choice=raw_site_choice,
                    input_fn=input_fn,
                    output_fn=output_fn,
                    state_path=Path(args.state_path),
                )
                if choices.get("cancelled"):
                    continue
                _execute_scrape(
                    site_type=str(choices["site_type"]),
                    start_url=str(choices["start_url"]),
                    max_pages=int(choices["max_pages"]),
                    target_records=int(choices["target_records"]),
                    top_covers=int(choices["top_covers"]),
                    reset=bool(choices["reset"]),
                    state_path=Path(args.state_path),
                    csv_path=Path(args.csv_path),
                    json_path=Path(args.json_path),
                    media_dir=Path(args.media_dir),
                    interactive_pause=True,
                )
            elif action == "summary":
                _show_saved_summaries(output_fn=output_fn)
            elif action == "reset":
                _reset_saved_progress(input_fn=input_fn, output_fn=output_fn)
            elif action == "test":
                suite = unittest.defaultTestLoader.discover("tests")
                unittest.TextTestRunner(verbosity=2).run(suite)
        except SystemExit:
            output_fn("Progress saved. Goodbye!")
            return 0
        except KeyboardInterrupt:
            output_fn("\nOperation paused. Returning to Website Menu...")
        except Exception as exc:
            logger.error("Operation failed: %s", exc)
            output_fn(f"\nSomething went wrong: {exc}")

        try:
            input_fn("\nPress Enter to return to the Website Menu...")
        except (KeyboardInterrupt, EOFError):
            output_fn("\nGoodbye!")
            return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    _configure_logging(verbose=args.verbose)

    should_prompt = args.interactive or (
        not args.no_interactive
        and argv is None
        and len(sys.argv) == 1
        and sys.stdin is not None
        and sys.stdin.isatty()
    )

    if should_prompt:
        return run_interactive_session(args)

    site_type = args.site
    start_url = args.start_url
    if site_type == "auto":
        inferred_type, normalized_url = resolve_website_choice(start_url)
        site_type = "books" if inferred_type == "custom_prompt" else inferred_type
        if normalized_url:
            start_url = normalized_url

    try:
        return _execute_scrape(
            site_type=site_type,
            start_url=start_url,
            max_pages=args.max_pages,
            target_records=args.target_records,
            top_covers=args.top_covers,
            reset=args.reset,
            state_path=Path(args.state_path),
            csv_path=Path(args.csv_path),
            json_path=Path(args.json_path),
            media_dir=Path(args.media_dir),
            interactive_pause=False,
        )
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
