"""Schema validation and deterministic item_id generation for scraped book records."""

from __future__ import annotations

import hashlib
import logging
import math
from typing import Any
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)

REQUIRED_FIELDS: tuple[str, ...] = (
    "item_id",
    "title",
    "upc",
    "category",
    "price_gbp",
    "rating_stars",
    "stock_quantity",
    "in_stock",
    "source_url",
)

EXPORT_FIELDS: tuple[str, ...] = REQUIRED_FIELDS + ("local_image_path",)


def canonicalize_url(url: str) -> str:
    """Normalize a URL by stripping whitespace and URL fragments."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    normalized_path = parsed.path or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), normalized_path, parsed.params, parsed.query, ""))


def compute_item_id(source_url: str, length: int = 16) -> str:
    """Return a deterministic short SHA-256 hex digest for a canonical product URL."""
    canonical = canonicalize_url(source_url)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:length]


def validate_record(record: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate a scraped product record against the required schema.

    Returns a tuple of (is_valid, error_messages).
    """
    errors: list[str] = []

    if not isinstance(record, dict):
        return False, ["Record must be a dictionary"]

    missing_fields: set[str] = set()
    for field in REQUIRED_FIELDS:
        if field not in record or record[field] is None:
            errors.append(f"Missing required field '{field}'")
            missing_fields.add(field)

    if "item_id" not in missing_fields:
        item_id = record["item_id"]
        if not isinstance(item_id, str) or len(item_id) != 16 or any(c not in "0123456789abcdef" for c in item_id):
            errors.append(f"Invalid item_id: {item_id!r}")

    for str_field in ("title", "upc", "category"):
        if str_field not in missing_fields:
            val = record[str_field]
            if not isinstance(val, str) or not val.strip():
                errors.append(f"Field '{str_field}' must be a non-empty string, got {val!r}")

    if "price_gbp" not in missing_fields:
        price = record["price_gbp"]
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price < 0:
            errors.append(f"Field 'price_gbp' must be a non-negative finite number, got {price!r}")

    if "rating_stars" not in missing_fields:
        rating = record["rating_stars"]
        if isinstance(rating, bool) or not isinstance(rating, int) or not (1 <= rating <= 5):
            errors.append(f"Field 'rating_stars' must be an integer between 1 and 5, got {rating!r}")

    if "stock_quantity" not in missing_fields:
        stock_qty = record["stock_quantity"]
        if isinstance(stock_qty, bool) or not isinstance(stock_qty, int) or stock_qty < 0:
            errors.append(f"Field 'stock_quantity' must be a non-negative integer, got {stock_qty!r}")

    if "in_stock" not in missing_fields:
        in_stock = record["in_stock"]
        if not isinstance(in_stock, bool):
            errors.append(f"Field 'in_stock' must be a boolean, got {in_stock!r}")

    if "source_url" not in missing_fields:
        source_url = record["source_url"]
        if not isinstance(source_url, str):
            errors.append(f"Field 'source_url' must be a string, got {source_url!r}")
        else:
            parsed = urlparse(source_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                errors.append(f"Field 'source_url' must be an absolute HTTP/HTTPS URL, got {source_url!r}")

    if "local_image_path" in record and record["local_image_path"] is not None:
        if not isinstance(record["local_image_path"], str):
            errors.append(f"Field 'local_image_path' must be a string or None, got {record['local_image_path']!r}")

    return (len(errors) == 0), errors
