"""Comprehensive unit and integration tests for the Books to Scrape scraper."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import requests
from requests.exceptions import RequestException, Timeout

from core.analytics import compute_analytics, download_top_rated_covers, export_to_csv, export_to_json
from core.http_client import HttpClient
from core.interactive import (
    prompt_main_action,
    prompt_pause_action,
    prompt_user_options,
    resolve_website_choice,
)
from core.parser import parse_catalog_page, parse_product_page
from core.scraper import BookScraper, build_arg_parser, run_interactive_session
from core.site_scrapers import GenericSiteScraper, QuotesScraper
from core.validator import compute_item_id, validate_record


def make_catalog_html(book_hrefs: list[str], next_href: str | None = None) -> str:
    items = "\n".join(
        f'<article class="product_pod"><h3><a href="{href}" title="Book">Book</a></h3></article>'
        for href in book_hrefs
    )
    next_li = f'<li class="next"><a href="{next_href}">next</a></li>' if next_href else ""
    return f"""
    <html>
      <body>
        <section>
          <ol class="row">{items}</ol>
          <ul class="pager">{next_li}</ul>
        </section>
      </body>
    </html>
    """


def make_product_html(
    title: str,
    upc: str,
    category: str,
    price_text: str,
    rating_word: str,
    stock_text: str,
    img_src: str = "../../media/cache/cover.jpg",
) -> str:
    return f"""
    <html>
      <body>
        <ul class="breadcrumb">
          <li><a href="../../index.html">Home</a></li>
          <li><a href="../category/books_1/index.html">Books</a></li>
          <li><a href="../category/books/cat_1/index.html">{category}</a></li>
          <li class="active">{title}</li>
        </ul>
        <div id="product_gallery">
          <div class="item active"><img src="{img_src}" alt="{title}" /></div>
        </div>
        <div class="col-sm-6 product_main">
          <h1>{title}</h1>
          <p class="price_color">{price_text}</p>
          <p class="instock availability">{stock_text}</p>
          <p class="star-rating {rating_word}"></p>
        </div>
        <table class="table table-striped">
          <tr><th>UPC</th><td>{upc}</td></tr>
          <tr><th>Availability</th><td>{stock_text}</td></tr>
        </table>
      </body>
    </html>
    """


class TestParserAndValidator(unittest.TestCase):
    def test_dynamic_dom_pagination_resolution(self) -> None:
        html = make_catalog_html(
            ["catalogue/book-1_1/index.html", "catalogue/book-2_2/index.html"],
            next_href="catalogue/page-2.html",
        )
        urls, next_url = parse_catalog_page(html, "http://books.toscrape.com/")
        self.assertEqual(
            urls,
            [
                "http://books.toscrape.com/catalogue/book-1_1/index.html",
                "http://books.toscrape.com/catalogue/book-2_2/index.html",
            ],
        )
        self.assertEqual(next_url, "http://books.toscrape.com/catalogue/page-2.html")

        # Relative next link from inside /catalogue/
        html_p2 = make_catalog_html(["book-3_3/index.html"], next_href="page-3.html")
        urls_p2, next_url_p2 = parse_catalog_page(html_p2, "http://books.toscrape.com/catalogue/page-2.html")
        self.assertEqual(urls_p2, ["http://books.toscrape.com/catalogue/book-3_3/index.html"])
        self.assertEqual(next_url_p2, "http://books.toscrape.com/catalogue/page-3.html")

    def test_parse_product_page_and_validate(self) -> None:
        product_url = "http://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
        html = make_product_html(
            title="A Light in the Attic",
            upc="a897fe39b1053632",
            category="Poetry",
            price_text="£51.77",
            rating_word="Three",
            stock_text="\n    In stock (22 available)\n",
        )
        record, img_url = parse_product_page(html, product_url)
        valid, errors = validate_record(record)
        self.assertTrue(valid, f"Expected valid record, got errors: {errors}")
        self.assertEqual(record["item_id"], compute_item_id(product_url))
        self.assertEqual(record["title"], "A Light in the Attic")
        self.assertEqual(record["upc"], "a897fe39b1053632")
        self.assertEqual(record["category"], "Poetry")
        self.assertEqual(record["price_gbp"], 51.77)
        self.assertEqual(record["rating_stars"], 3)
        self.assertEqual(record["stock_quantity"], 22)
        self.assertTrue(record["in_stock"])
        self.assertEqual(record["source_url"], product_url)
        self.assertEqual(img_url, "http://books.toscrape.com/media/cache/cover.jpg")

    def test_validate_rejects_malformed_records(self) -> None:
        bad = {
            "item_id": "not-hex",
            "title": "",
            "upc": None,
            "category": "Poetry",
            "price_gbp": -5.0,
            "rating_stars": True,
            "stock_quantity": -1,
            "in_stock": "yes",
            "source_url": "ftp://invalid",
        }
        valid, errors = validate_record(bad)
        self.assertFalse(valid)
        self.assertGreaterEqual(len(errors), 5)


class TestHttpClientRetriesAndHeaders(unittest.TestCase):
    def test_realistic_headers_present(self) -> None:
        client = HttpClient(max_retries=1, jitter_range=(1.0, 2.5))
        self.assertIn("User-Agent", client.session.headers)
        self.assertIn("Accept-Language", client.session.headers)
        self.assertIn("Referer", client.session.headers)

    @patch("core.http_client.time.sleep")
    def test_jitter_between_requests(self, mock_sleep: MagicMock) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.headers = {}
        ok_resp = MagicMock(status_code=200)
        ok_resp.raise_for_status.return_value = None
        mock_session.get.return_value = ok_resp

        client = HttpClient(max_retries=3, jitter_range=(1.0, 2.5), session=mock_session)
        client.get("http://books.toscrape.com/")
        mock_sleep.assert_not_called()

        client.get("http://books.toscrape.com/catalogue/page-2.html", referer="http://books.toscrape.com/")
        mock_sleep.assert_called_once()
        sleep_arg = mock_sleep.call_args[0][0]
        self.assertGreaterEqual(sleep_arg, 1.0)
        self.assertLessEqual(sleep_arg, 2.5)

    @patch("core.http_client.time.sleep")
    def test_exponential_backoff_retries_on_429_5xx_timeout(self, mock_sleep: MagicMock) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.headers = {}

        resp_429 = MagicMock(status_code=429, headers={})
        resp_503 = MagicMock(status_code=503, headers={})
        resp_ok = MagicMock(status_code=200, headers={})
        resp_ok.raise_for_status.return_value = None

        mock_session.get.side_effect = [Timeout("timed out"), resp_429, resp_503, resp_ok]

        client = HttpClient(max_retries=3, backoff_base=1.0, jitter_range=(0.0, 0.0), session=mock_session)
        result = client.get("http://books.toscrape.com/")
        self.assertIs(result, resp_ok)
        self.assertEqual(mock_session.get.call_count, 4)
        self.assertEqual(mock_sleep.call_count, 3)

    @patch("core.http_client.time.sleep")
    def test_exhausted_retries_raise(self, mock_sleep: MagicMock) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.headers = {}
        mock_session.get.side_effect = RequestException("connection reset")

        client = HttpClient(max_retries=3, backoff_base=0.1, jitter_range=(0.0, 0.0), session=mock_session)
        with self.assertRaises(RequestException):
            client.get("http://books.toscrape.com/")
        self.assertEqual(mock_session.get.call_count, 4)


class TestScraperCheckpointResumeAndBonus(unittest.TestCase):
    def _build_fake_site(self) -> tuple[dict[str, tuple[int, bytes]], list[str]]:
        """Create a 5-page, 25-book site (with 1 malformed book) for end-to-end tests."""
        pages: dict[str, tuple[int, bytes]] = {}
        expected_valid_urls: list[str] = []
        book_idx = 0

        for page_num in range(1, 6):
            page_url = (
                "http://books.toscrape.com/"
                if page_num == 1
                else f"http://books.toscrape.com/catalogue/page-{page_num}.html"
            )
            next_href = (
                f"catalogue/page-{page_num + 1}.html"
                if page_num == 1
                else (f"page-{page_num + 1}.html" if page_num < 5 else None)
            )

            hrefs = []
            for slot in range(5):
                book_idx += 1
                slug = f"book-{book_idx}_{book_idx}/index.html"
                href = f"catalogue/{slug}" if page_num == 1 else slug
                hrefs.append(href)
                full_url = f"http://books.toscrape.com/catalogue/{slug}"

                cover_url = f"http://books.toscrape.com/media/cache/cover_{book_idx}.jpg"
                pages[cover_url] = (200, b"\xff\xd8\xff\xe0FAKEJPEG" + str(book_idx).encode("ascii"))

                if book_idx == 7:
                    # Malformed item: missing UPC
                    html = make_product_html(
                        title=f"Broken Book {book_idx}",
                        upc="",
                        category="Poetry",
                        price_text="£12.00",
                        rating_word="Four",
                        stock_text="In stock (5 available)",
                        img_src=f"../../media/cache/cover_{book_idx}.jpg",
                    )
                else:
                    expected_valid_urls.append(full_url)
                    rating_words = ["One", "Two", "Three", "Four", "Five"]
                    rating = rating_words[(book_idx - 1) % 5]
                    price = f"£{10.0 + book_idx:.2f}"
                    category = "Fiction" if book_idx % 2 == 0 else "Poetry"
                    html = make_product_html(
                        title=f"Book Title {book_idx}",
                        upc=f"upc-{book_idx:04d}",
                        category=category,
                        price_text=price,
                        rating_word=rating,
                        stock_text=f"In stock ({book_idx} available)",
                        img_src=f"../../media/cache/cover_{book_idx}.jpg",
                    )
                pages[full_url] = (200, html.encode("utf-8"))

            cat_html = make_catalog_html(hrefs, next_href=next_href)
            pages[page_url] = (200, cat_html.encode("utf-8"))

        return pages, expected_valid_urls

    def test_interrupted_run_resumes_without_duplicates_and_links_covers(self) -> None:
        pages, expected_valid_urls = self._build_fake_site()
        calls_seen: list[str] = []
        crash_after_calls = 10  # Interrupt mid-way through page 2

        class FakeSession(requests.Session):
            def __init__(self, should_crash: bool) -> None:
                super().__init__()
                self.should_crash = should_crash

            def get(self, url: str, **kwargs: Any) -> MagicMock:  # type: ignore[override]
                calls_seen.append(url)
                if self.should_crash and len(calls_seen) > crash_after_calls:
                    raise KeyboardInterrupt("Simulated network/power interruption")
                status, body = pages[url]
                resp = MagicMock()
                resp.status_code = status
                resp.content = body
                resp.encoding = "utf-8"
                resp.text = body.decode("utf-8", errors="replace")
                resp.headers = {}
                resp.raise_for_status.return_value = None
                return resp

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            state_path = root / "scraper_state.json"
            csv_path = root / "output" / "books.csv"
            json_path = root / "output" / "books.json"
            media_dir = root / "media"

            # Run 1: interrupted mid-run
            client1 = HttpClient(max_retries=1, jitter_range=(0.0, 0.0), session=FakeSession(should_crash=True))
            scraper1 = BookScraper(
                max_pages=5,
                target_records=25,
                state_path=state_path,
                csv_path=csv_path,
                json_path=json_path,
                media_dir=media_dir,
                top_covers=10,
                http_client=client1,
            )
            with self.assertRaises(KeyboardInterrupt):
                scraper1.run()

            self.assertTrue(state_path.exists())
            partial_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(len(partial_state["completed_pages"]), 1)
            partial_count = len(partial_state["scraped_item_ids"])
            self.assertGreater(partial_count, 0)
            self.assertLess(partial_count, 24)

            # Run 2: resume cleanly from checkpoint
            calls_seen.clear()
            client2 = HttpClient(max_retries=1, jitter_range=(0.0, 0.0), session=FakeSession(should_crash=False))
            scraper2 = BookScraper(
                max_pages=5,
                target_records=25,
                state_path=state_path,
                csv_path=csv_path,
                json_path=json_path,
                media_dir=media_dir,
                top_covers=10,
                http_client=client2,
            )
            analytics = scraper2.run()

            # Page 1 should not be re-fetched on resume
            self.assertNotIn("http://books.toscrape.com/", calls_seen)
            # 24 valid books (1 malformed skipped without crashing)
            self.assertEqual(analytics["total_records"], 24)

            saved_json = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved_json), 24)
            self.assertEqual(len({r["item_id"] for r in saved_json}), 24)

            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                csv_rows = list(csv.DictReader(handle))
            self.assertEqual(len(csv_rows), 24)
            linked_covers = [r["local_image_path"] for r in csv_rows if r["local_image_path"]]
            self.assertEqual(len(linked_covers), 10)
            for cover_rel in linked_covers:
                self.assertTrue(Path(cover_rel).exists())
                self.assertTrue(cover_rel.endswith(".jpg"))

            # Run 3: re-running after completion should not duplicate records or re-scrape pages
            calls_seen.clear()
            client3 = HttpClient(max_retries=1, jitter_range=(0.0, 0.0), session=FakeSession(should_crash=False))
            scraper3 = BookScraper(
                max_pages=5,
                target_records=25,
                state_path=state_path,
                csv_path=csv_path,
                json_path=json_path,
                media_dir=media_dir,
                top_covers=10,
                http_client=client3,
            )
            analytics3 = scraper3.run()
            self.assertEqual(analytics3["total_records"], 24)
            self.assertEqual(calls_seen, [])

            final_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(final_state["malformed_count"], 2)
            self.assertEqual(len(final_state["completed_pages"]), 5)


class TestInteractiveMenuAndMultiSiteScrapers(unittest.TestCase):
    def test_resolve_website_choice_by_number_name_and_url(self) -> None:
        self.assertEqual(resolve_website_choice("1"), ("books", "http://books.toscrape.com/"))
        self.assertEqual(resolve_website_choice("Books to Scrape"), ("books", "http://books.toscrape.com/"))
        self.assertEqual(resolve_website_choice("quotes"), ("quotes", "http://quotes.toscrape.com/"))
        self.assertEqual(resolve_website_choice("3"), ("custom_prompt", ""))
        self.assertEqual(resolve_website_choice("example.com/shop"), ("generic", "http://example.com/shop"))

    def test_prompt_user_options_custom_website_and_settings(self) -> None:
        answers = iter(["3", "https://example.org/items", "3", "2", "15"])
        printed: list[str] = []
        with tempfile.TemporaryDirectory() as tmpdir:
            opts = prompt_user_options(
                input_fn=lambda _: next(answers),
                output_fn=printed.append,
                state_path=Path(tmpdir) / "state.json",
            )
        self.assertFalse(opts["cancelled"])
        self.assertEqual(opts["site_type"], "generic")
        self.assertEqual(opts["start_url"], "https://example.org/items")
        self.assertEqual(opts["max_pages"], 2)
        self.assertEqual(opts["target_records"], 15)
        self.assertTrue(any("Which website data do you want to scrape?" in line for line in printed))

    def test_prompt_pause_action(self) -> None:
        self.assertEqual(prompt_pause_action(12, "scraper_state.json", input_fn=lambda _: "1", output_fn=lambda _: None), "resume")
        self.assertEqual(prompt_pause_action(12, "scraper_state.json", input_fn=lambda _: "2", output_fn=lambda _: None), "menu")
        self.assertEqual(prompt_pause_action(12, "scraper_state.json", input_fn=lambda _: "3", output_fn=lambda _: None), "exit")

    def test_main_menu_loop_runs_multiple_operations_until_exit(self) -> None:
        # Option 4 (summary) -> Enter to return -> Option 6 (exit)
        answers = iter(["4", "", "6"])
        printed: list[str] = []
        args = build_arg_parser().parse_args([])
        exit_code = run_interactive_session(
            args,
            input_fn=lambda _: next(answers),
            output_fn=printed.append,
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(sum("WHICH WEBSITE DO YOU WANT TO SCRAPE?" in line for line in printed), 2)
        self.assertIn("Goodbye!", printed[-1])

    def test_prompt_main_action_accepts_website_or_menu_options(self) -> None:
        answers = iter(["", "5"])
        printed: list[str] = []
        action, site = prompt_main_action(input_fn=lambda _: next(answers), output_fn=printed.append)
        self.assertEqual(action, "reset")
        self.assertEqual(site, "")
        self.assertTrue(any("Please choose 1, 2, 3, 4, 5, or 6." in line for line in printed))

        action2, site2 = prompt_main_action(input_fn=lambda _: "1", output_fn=lambda _: None)
        self.assertEqual((action2, site2), ("scrape", "1"))

    def test_quotes_and_generic_scrapers(self) -> None:
        pages: dict[str, bytes] = {
            "http://quotes.toscrape.com/": (
                b'<html><body><div class="quote"><span class="text">"Test quote"</span>'
                b'<small class="author">Ada</small><a href="/author/Ada">about</a>'
                b'<div class="tags"><a class="tag">tech</a></div></div>'
                b'<ul class="pager"><li class="next"><a href="/page/2/">Next</a></li></ul></body></html>'
            ),
            "http://quotes.toscrape.com/author/Ada": (
                b'<html><body><span class="author-born-date">Dec 10</span>'
                b'<span class="author-born-location">London</span></body></html>'
            ),
            "https://example.org/p1": (
                b'<html><head><title>Page 1</title><meta name="description" content="First"></head>'
                b'<body><h1>Hello</h1><a href="/p2">Next</a></body></html>'
            ),
        }

        class MockSession(requests.Session):
            def get(self, url: str, **kwargs: Any) -> MagicMock:  # type: ignore[override]
                body = pages[url]
                resp = MagicMock()
                resp.status_code = 200
                resp.content = body
                resp.encoding = "utf-8"
                resp.text = body.decode("utf-8")
                resp.headers = {}
                resp.raise_for_status.return_value = None
                return resp

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            q_client = HttpClient(max_retries=1, jitter_range=(0.0, 0.0), session=MockSession())
            q_scraper = QuotesScraper(
                max_pages=1,
                target_records=5,
                state_path=root / "q_state.json",
                csv_path=root / "quotes.csv",
                json_path=root / "quotes.json",
                http_client=q_client,
            )
            q_stats = q_scraper.run()
            self.assertEqual(q_stats["total_records"], 1)
            self.assertTrue((root / "quotes.csv").exists())

            g_client = HttpClient(max_retries=1, jitter_range=(0.0, 0.0), session=MockSession())
            g_scraper = GenericSiteScraper(
                start_url="https://example.org/p1",
                max_pages=1,
                target_records=5,
                state_path=root / "g_state.json",
                csv_path=root / "custom.csv",
                json_path=root / "custom.json",
                http_client=g_client,
            )
            g_stats = g_scraper.run()
            self.assertEqual(g_stats["total_records"], 1)
            self.assertTrue((root / "custom.json").exists())


if __name__ == "__main__":
    unittest.main()
