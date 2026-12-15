"""DOM parsers for Books to Scrape catalog listing and product detail pages."""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core.validator import canonicalize_url, compute_item_id

RATING_WORD_TO_INT: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}

_PRICE_PATTERN = re.compile(r"(\d+(?:\.\d+)?)")
_STOCK_PATTERN = re.compile(r"\((\d+)\s+available\)", re.IGNORECASE)


def parse_catalog_page(html: str, page_url: str) -> tuple[list[str], Optional[str]]:
    """Parse a catalog listing page for product detail URLs and the dynamic next-page URL.

    Follows the DOM `li.next > a[href]` link instead of hardcoding page URLs.
    """
    soup = BeautifulSoup(html, "html.parser")
    product_urls: list[str] = []
    seen: set[str] = set()

    for anchor in soup.select("article.product_pod h3 a[href]"):
        href = anchor.get("href")
        if not href:
            continue
        resolved = canonicalize_url(urljoin(page_url, str(href)))
        if resolved not in seen:
            seen.add(resolved)
            product_urls.append(resolved)

    next_anchor = soup.select_one("ul.pager li.next a[href], li.next a[href]")
    next_page_url: Optional[str] = None
    if next_anchor and next_anchor.get("href"):
        next_page_url = canonicalize_url(urljoin(page_url, str(next_anchor["href"])))

    return product_urls, next_page_url


def _parse_price_gbp(raw_price: str) -> Optional[float]:
    match = _PRICE_PATTERN.search(raw_price)
    if not match:
        return None
    return round(float(match.group(1)), 2)


def _parse_rating_stars(classes: Optional[list[str]]) -> Optional[int]:
    if not classes:
        return None
    for cls in classes:
        rating = RATING_WORD_TO_INT.get(cls.strip().lower())
        if rating is not None:
            return rating
    return None


def _parse_stock(availability_text: str) -> tuple[int, bool]:
    cleaned = " ".join(availability_text.split())
    qty_match = _STOCK_PATTERN.search(cleaned)
    quantity = int(qty_match.group(1)) if qty_match else 0
    in_stock = "in stock" in cleaned.lower() and quantity > 0
    return quantity, in_stock


def _extract_category(soup: BeautifulSoup) -> str:
    breadcrumb_links = soup.select("ul.breadcrumb li a")
    if len(breadcrumb_links) >= 3:
        return breadcrumb_links[2].get_text(strip=True)
    if len(breadcrumb_links) >= 2:
        return breadcrumb_links[-1].get_text(strip=True)
    return ""


def _extract_product_table(soup: BeautifulSoup) -> dict[str, str]:
    table_data: dict[str, str] = {}
    for row in soup.select("table.table-striped tr"):
        header = row.find("th")
        value = row.find("td")
        if header and value:
            key = header.get_text(strip=True).lower()
            table_data[key] = value.get_text(strip=True)
    return table_data


def parse_product_page(html: str, product_url: str) -> tuple[dict[str, Any], Optional[str]]:
    """Parse an individual product detail page into a sanitized record and optional cover image URL."""
    soup = BeautifulSoup(html, "html.parser")

    canonical_link = soup.select_one('link[rel="canonical"][href]')
    raw_source_url = (
        urljoin(product_url, str(canonical_link["href"]))
        if canonical_link and canonical_link.get("href")
        else product_url
    )
    source_url = canonicalize_url(raw_source_url)
    item_id = compute_item_id(source_url)

    title_el = soup.select_one("div.product_main h1")
    title = title_el.get_text(strip=True) if title_el else ""

    price_el = soup.select_one("div.product_main p.price_color")
    price_gbp = _parse_price_gbp(price_el.get_text(strip=True)) if price_el else None

    rating_el = soup.select_one("div.product_main p.star-rating")
    rating_stars = _parse_rating_stars(rating_el.get("class") if rating_el else None)

    table_data = _extract_product_table(soup)
    upc = table_data.get("upc", "")

    avail_el = soup.select_one("div.product_main p.instock.availability, div.product_main p.availability")
    avail_text = avail_el.get_text(" ", strip=True) if avail_el else table_data.get("availability", "")
    stock_quantity, in_stock = _parse_stock(avail_text) if avail_text else (None, None)

    category = _extract_category(soup)

    img_el = soup.select_one("div.item.active img[src], div#product_gallery img[src]")
    image_url: Optional[str] = None
    if img_el and img_el.get("src"):
        image_url = canonicalize_url(urljoin(source_url, str(img_el["src"])))

    record: dict[str, Any] = {
        "item_id": item_id,
        "title": title,
        "upc": upc,
        "category": category,
        "price_gbp": price_gbp,
        "rating_stars": rating_stars,
        "stock_quantity": stock_quantity,
        "in_stock": in_stock,
        "source_url": source_url,
        "local_image_path": "",
    }
    return record, image_url
