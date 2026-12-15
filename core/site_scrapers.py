"""Additional checkpoint-enabled scrapers for Quotes to Scrape and custom permitted URLs."""

from __future__ import annotations

import csv
import io
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
from requests.exceptions import RequestException

from core.checkpoint import CheckpointManager, ScraperState, atomic_write_text
from core.http_client import HttpClient
from core.validator import canonicalize_url, compute_item_id

logger = logging.getLogger(__name__)


def _decode_html(response: Any) -> str:
    encoding = getattr(response, "encoding", None)
    if not encoding or encoding.lower() == "iso-8859-1":
        return response.content.decode("utf-8", errors="replace")
    return response.text


def check_robots_allowed(target_url: str, http_client: HttpClient, user_agent: str = "*") -> tuple[bool, str]:
    """Check robots.txt for `target_url`. Returns (allowed, explanation)."""
    parsed = urlparse(target_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = http_client.get(robots_url, referer=target_url)
        rp.parse(_decode_html(resp).splitlines())
        allowed = rp.can_fetch(user_agent, target_url)
        if not allowed:
            return False, f"Blocked by {robots_url} for User-agent '{user_agent}'."
        return True, f"Permitted by {robots_url}."
    except RequestException as exc:
        return True, f"Could not fetch {robots_url} ({exc}); proceed only if you have permission."


class QuotesScraper:
    """Two-stage checkpoint-enabled scraper for Quotes to Scrape (http://quotes.toscrape.com/)."""

    FIELDS = ("item_id", "quote_text", "author", "author_born", "tags", "source_url")

    def __init__(
        self,
        start_url: str = "http://quotes.toscrape.com/",
        max_pages: int = 5,
        target_records: int = 50,
        state_path: Path = Path("scraper_state_quotes.json"),
        csv_path: Path = Path("output/quotes.csv"),
        json_path: Path = Path("output/quotes.json"),
        http_client: Optional[HttpClient] = None,
    ) -> None:
        self.start_url = canonicalize_url(start_url)
        self.max_pages = max_pages
        self.target_records = target_records
        self.state_path = Path(state_path)
        self.csv_path = Path(csv_path)
        self.json_path = Path(json_path)
        self.http_client = http_client or HttpClient(max_retries=3, jitter_range=(1.0, 2.5))
        self.checkpoint = CheckpointManager(state_path=self.state_path, records_path=self.json_path)

    def _load_existing_records(self) -> list[dict[str, Any]]:
        if not self.json_path.exists():
            return []
        try:
            data = json.loads(self.json_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [r for r in data if isinstance(r, dict) and r.get("item_id")]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_outputs(self, records: list[dict[str, Any]]) -> None:
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for r in records:
            iid = r.get("item_id")
            if iid and iid not in seen:
                seen.add(iid)
                unique.append(r)

        atomic_write_text(self.json_path, json.dumps(unique, indent=2, ensure_ascii=False))
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(self.FIELDS), extrasaction="ignore")
        writer.writeheader()
        for r in unique:
            writer.writerow({k: r.get(k, "") for k in self.FIELDS})
        atomic_write_text(self.csv_path, buf.getvalue())

    def run(self, reset: bool = False) -> dict[str, Any]:
        if reset:
            self.checkpoint.reset()
            self.json_path.unlink(missing_ok=True)
            self.csv_path.unlink(missing_ok=True)

        state = self.checkpoint.load_state(self.start_url)
        records = self._load_existing_records()
        known_ids: set[str] = set(state.scraped_item_ids) | {r["item_id"] for r in records}
        author_cache: dict[str, str] = {}

        completed = set(state.completed_pages)
        if len(completed) >= self.max_pages or len(records) >= self.target_records:
            page_url = None
        elif state.current_page_url and canonicalize_url(state.current_page_url) not in completed:
            page_url = canonicalize_url(state.current_page_url)
        elif state.next_page_url and canonicalize_url(state.next_page_url) not in completed:
            page_url = canonicalize_url(state.next_page_url)
        elif not completed:
            page_url = self.start_url
        else:
            page_url = None

        referer = state.completed_pages[-1] if state.completed_pages else self.start_url

        while (
            page_url is not None
            and len(state.completed_pages) < self.max_pages
            and len(records) < self.target_records
        ):
            page_url = canonicalize_url(page_url)
            state.current_page_url = page_url
            self.checkpoint.save_state(state)

            logger.info("Fetching quotes page %d/%d: %s", len(state.completed_pages) + 1, self.max_pages, page_url)
            resp = self.http_client.get(page_url, referer=referer)
            soup = BeautifulSoup(_decode_html(resp), "html.parser")

            next_a = soup.select_one("ul.pager li.next a[href], li.next a[href]")
            next_page_url = canonicalize_url(urljoin(page_url, str(next_a["href"]))) if next_a and next_a.get("href") else None
            state.next_page_url = next_page_url
            self.checkpoint.save_state(state)

            for quote_div in soup.select("div.quote"):
                if len(records) >= self.target_records:
                    break
                text_el = quote_div.select_one("span.text")
                author_el = quote_div.select_one("small.author")
                about_el = quote_div.select_one('a[href*="/author/"]')
                tags = [t.get_text(strip=True) for t in quote_div.select("div.tags a.tag")]

                quote_text = text_el.get_text(strip=True) if text_el else ""
                author = author_el.get_text(strip=True) if author_el else ""
                if not quote_text or not author:
                    continue

                item_id = compute_item_id(f"{page_url}#{author}:{quote_text}")
                if item_id in known_ids:
                    continue

                author_url = canonicalize_url(urljoin(page_url, str(about_el["href"]))) if about_el and about_el.get("href") else page_url
                author_born = author_cache.get(author_url, "")
                if about_el and author_url not in author_cache:
                    try:
                        author_resp = self.http_client.get(author_url, referer=page_url)
                        author_soup = BeautifulSoup(_decode_html(author_resp), "html.parser")
                        born_date = author_soup.select_one("span.author-born-date")
                        born_loc = author_soup.select_one("span.author-born-location")
                        parts = [
                            born_date.get_text(strip=True) if born_date else "",
                            born_loc.get_text(strip=True) if born_loc else "",
                        ]
                        author_born = " ".join(p for p in parts if p)
                        author_cache[author_url] = author_born
                    except RequestException as exc:
                        logger.warning("Failed to fetch author bio %s: %s", author_url, exc)

                record = {
                    "item_id": item_id,
                    "quote_text": quote_text,
                    "author": author,
                    "author_born": author_born,
                    "tags": ", ".join(tags),
                    "source_url": author_url,
                }
                records.append(record)
                known_ids.add(item_id)
                if item_id not in state.scraped_item_ids:
                    state.scraped_item_ids.append(item_id)

                self._save_outputs(records)
                self.checkpoint.save_state(state)
                logger.info("[%d/%d] Scraped quote by %s", len(records), self.target_records, author)

            if page_url not in state.completed_pages:
                state.completed_pages.append(page_url)
            state.current_page_url = (
                next_page_url if len(state.completed_pages) < self.max_pages and len(records) < self.target_records else None
            )
            self.checkpoint.save_state(state)
            referer = page_url
            page_url = next_page_url

        self._save_outputs(records)
        top_authors = Counter(r["author"] for r in records).most_common(5)
        print("\n" + "=" * 64)
        print("QUOTES TO SCRAPE — DATASET SUMMARY")
        print("=" * 64)
        print(f"Total Validated Quotes : {len(records)}")
        print(f"CSV Saved To           : {self.csv_path}")
        print(f"JSON Saved To          : {self.json_path}")
        if top_authors:
            print("Top Authors:")
            for name, cnt in top_authors:
                print(f"  - {name:<28} {cnt} quotes")
        print("=" * 64)
        return {"total_records": len(records), "top_authors": top_authors}


class GenericSiteScraper:
    """Checkpoint-enabled scraper for any user-specified permitted website with dynamic next links."""

    FIELDS = ("item_id", "title", "meta_description", "headings_count", "links_count", "source_url")

    def __init__(
        self,
        start_url: str,
        max_pages: int = 5,
        target_records: int = 20,
        state_path: Path = Path("scraper_state_custom.json"),
        csv_path: Path = Path("output/custom_scrape.csv"),
        json_path: Path = Path("output/custom_scrape.json"),
        http_client: Optional[HttpClient] = None,
    ) -> None:
        self.start_url = canonicalize_url(start_url)
        self.max_pages = max_pages
        self.target_records = target_records
        self.state_path = Path(state_path)
        self.csv_path = Path(csv_path)
        self.json_path = Path(json_path)
        self.http_client = http_client or HttpClient(max_retries=3, jitter_range=(1.0, 2.5))
        self.checkpoint = CheckpointManager(state_path=self.state_path, records_path=self.json_path)

    def _find_next_url(self, soup: BeautifulSoup, current_url: str) -> Optional[str]:
        selectors = (
            'link[rel="next"][href]',
            'a[rel="next"][href]',
            "li.next a[href]",
            "a.next[href]",
        )
        for sel in selectors:
            el = soup.select_one(sel)
            if el and el.get("href"):
                return canonicalize_url(urljoin(current_url, str(el["href"])))

        for anchor in soup.select("a[href]"):
            label = anchor.get_text(" ", strip=True).lower()
            if label in ("next", "next >", "next page", "›", "»"):
                return canonicalize_url(urljoin(current_url, str(anchor["href"])))
        return None

    def _save_outputs(self, records: list[dict[str, Any]]) -> None:
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for r in records:
            iid = r.get("item_id")
            if iid and iid not in seen:
                seen.add(iid)
                unique.append(r)

        atomic_write_text(self.json_path, json.dumps(unique, indent=2, ensure_ascii=False))
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(self.FIELDS), extrasaction="ignore")
        writer.writeheader()
        for r in unique:
            writer.writerow({k: r.get(k, "") for k in self.FIELDS})
        atomic_write_text(self.csv_path, buf.getvalue())

    def run(self, reset: bool = False) -> dict[str, Any]:
        if reset:
            self.checkpoint.reset()
            self.json_path.unlink(missing_ok=True)
            self.csv_path.unlink(missing_ok=True)

        state: ScraperState = self.checkpoint.load_state(self.start_url)
        records: list[dict[str, Any]] = []
        if self.json_path.exists():
            try:
                loaded = json.loads(self.json_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    records = [r for r in loaded if isinstance(r, dict) and r.get("item_id")]
            except (OSError, json.JSONDecodeError):
                pass

        known_ids = set(state.scraped_item_ids) | {r["item_id"] for r in records}
        completed = set(state.completed_pages)

        if len(completed) >= self.max_pages or len(records) >= self.target_records:
            page_url = None
        elif state.current_page_url and canonicalize_url(state.current_page_url) not in completed:
            page_url = canonicalize_url(state.current_page_url)
        elif state.next_page_url and canonicalize_url(state.next_page_url) not in completed:
            page_url = canonicalize_url(state.next_page_url)
        elif not completed:
            page_url = self.start_url
        else:
            page_url = None

        referer = self.start_url
        while (
            page_url is not None
            and len(state.completed_pages) < self.max_pages
            and len(records) < self.target_records
        ):
            page_url = canonicalize_url(page_url)
            item_id = compute_item_id(page_url)
            state.current_page_url = page_url
            self.checkpoint.save_state(state)

            logger.info("Fetching page %d/%d: %s", len(state.completed_pages) + 1, self.max_pages, page_url)
            resp = self.http_client.get(page_url, referer=referer)
            soup = BeautifulSoup(_decode_html(resp), "html.parser")
            next_url = self._find_next_url(soup, page_url)
            state.next_page_url = next_url

            if item_id not in known_ids:
                title_el = soup.select_one("title")
                h1_el = soup.select_one("h1")
                desc_el = soup.select_one('meta[name="description"]')
                title = (
                    title_el.get_text(strip=True)
                    if title_el and title_el.get_text(strip=True)
                    else (h1_el.get_text(strip=True) if h1_el else page_url)
                )
                desc = str(desc_el.get("content", "")).strip() if desc_el else ""
                headings_count = len(soup.select("h1, h2, h3"))
                links_count = len(soup.select("a[href]"))

                record = {
                    "item_id": item_id,
                    "title": title,
                    "meta_description": desc,
                    "headings_count": headings_count,
                    "links_count": links_count,
                    "source_url": page_url,
                }
                records.append(record)
                known_ids.add(item_id)
                if item_id not in state.scraped_item_ids:
                    state.scraped_item_ids.append(item_id)
                self._save_outputs(records)

            if page_url not in state.completed_pages:
                state.completed_pages.append(page_url)
            state.current_page_url = (
                next_url if len(state.completed_pages) < self.max_pages and len(records) < self.target_records else None
            )
            self.checkpoint.save_state(state)
            referer = page_url
            page_url = next_url

        self._save_outputs(records)
        print("\n" + "=" * 64)
        print("CUSTOM WEBSITE — SCRAPE SUMMARY")
        print("=" * 64)
        print(f"Target Start URL       : {self.start_url}")
        print(f"Total Pages Collected  : {len(records)}")
        print(f"CSV Saved To           : {self.csv_path}")
        print(f"JSON Saved To          : {self.json_path}")
        print("=" * 64)
        return {"total_records": len(records), "start_url": self.start_url}
