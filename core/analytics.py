"""Dataset export (CSV/JSON), top-10 cover image downloader, and console analytics."""

from __future__ import annotations

import csv
import io
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

from requests.exceptions import RequestException

from core.checkpoint import atomic_write_bytes, atomic_write_text
from core.http_client import HttpClient
from core.validator import EXPORT_FIELDS

logger = logging.getLogger(__name__)


def deduplicate_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate records by deterministic `item_id`, preserving first-seen order."""
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for record in records:
        item_id = record.get("item_id")
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        unique.append(record)
    return unique


def export_to_json(records: list[dict[str, Any]], output_path: Path) -> Path:
    """Write validated, deduplicated records to a JSON file atomically."""
    unique_records = deduplicate_records(records)
    payload = json.dumps(unique_records, indent=2, ensure_ascii=False)
    atomic_write_text(Path(output_path), payload)
    logger.info("Saved %d records to JSON: %s", len(unique_records), output_path)
    return Path(output_path)


def export_to_csv(records: list[dict[str, Any]], output_path: Path) -> Path:
    """Write validated, deduplicated records to a CSV file atomically."""
    unique_records = deduplicate_records(records)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(EXPORT_FIELDS), extrasaction="ignore")
    writer.writeheader()
    for record in unique_records:
        row = {field: record.get(field, "") for field in EXPORT_FIELDS}
        writer.writerow(row)

    atomic_write_text(Path(output_path), buffer.getvalue())
    logger.info("Saved %d records to CSV: %s", len(unique_records), output_path)
    return Path(output_path)


def download_top_rated_covers(
    records: list[dict[str, Any]],
    image_urls: dict[str, str],
    http_client: HttpClient,
    media_dir: Path,
    top_n: int = 10,
) -> list[Path]:
    """Download `.jpg` cover images for the top `top_n` highest-rated books and link paths."""
    if not records or top_n <= 0:
        return []

    media_path = Path(media_dir)
    media_path.mkdir(parents=True, exist_ok=True)

    ranked = sorted(
        enumerate(records),
        key=lambda pair: (-int(pair[1]["rating_stars"]), -float(pair[1]["price_gbp"]), pair[0]),
    )
    selected = [record for _, record in ranked[:top_n]]
    selected_ids = {record["item_id"] for record in selected}

    # Ensure only top N books carry local_image_path if re-evaluated
    for record in records:
        if record["item_id"] not in selected_ids:
            record["local_image_path"] = ""

    downloaded_paths: list[Path] = []
    for record in selected:
        item_id = record["item_id"]
        target_file = media_path / f"{item_id}.jpg"
        linked_path = target_file.as_posix()

        if target_file.exists() and target_file.stat().st_size > 0:
            record["local_image_path"] = linked_path
            downloaded_paths.append(target_file)
            logger.debug("Cover image already cached for %s at %s", item_id, linked_path)
            continue

        cover_url = image_urls.get(item_id)
        if not cover_url:
            logger.warning("Missing cover image URL for top-rated book %s (%s)", item_id, record["title"])
            continue

        try:
            response = http_client.get(cover_url, referer=record["source_url"])
            atomic_write_bytes(target_file, response.content)
            record["local_image_path"] = linked_path
            downloaded_paths.append(target_file)
            logger.info("Downloaded cover image for '%s' -> %s", record["title"], linked_path)
        except (RequestException, OSError) as exc:
            logger.error("Failed to download cover image %s for %s: %s", cover_url, item_id, exc)

    return downloaded_paths


def compute_analytics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute dataset summary metrics including category breakdown and price extremes."""
    unique_records = deduplicate_records(records)
    total = len(unique_records)
    if total == 0:
        return {
            "total_records": 0,
            "average_price_gbp": 0.0,
            "category_breakdown": {},
            "cheapest_book": None,
            "most_expensive_book": None,
        }

    total_price = sum(float(r["price_gbp"]) for r in unique_records)
    avg_price = round(total_price / total, 2)

    grouped: dict[str, list[float]] = defaultdict(list)
    for record in unique_records:
        grouped[str(record["category"])].append(float(record["price_gbp"]))

    category_breakdown = {
        cat: {
            "count": len(prices),
            "average_price_gbp": round(sum(prices) / len(prices), 2),
        }
        for cat, prices in sorted(grouped.items(), key=lambda item: (-len(item[1]), item[0]))
    }

    cheapest = min(unique_records, key=lambda r: (float(r["price_gbp"]), r["title"]))
    most_expensive = max(unique_records, key=lambda r: (float(r["price_gbp"]), r["title"]))

    return {
        "total_records": total,
        "average_price_gbp": avg_price,
        "category_breakdown": category_breakdown,
        "cheapest_book": cheapest,
        "most_expensive_book": most_expensive,
    }


def format_summary(records: list[dict[str, Any]]) -> str:
    """Format analytics summary as a clean console report."""
    stats = compute_analytics(records)
    lines = [
        "",
        "=" * 64,
        "BOOKS TO SCRAPE — DATASET SUMMARY",
        "=" * 64,
        f"Total Validated Records : {stats['total_records']}",
        f"Average Book Price (GBP): £{stats['average_price_gbp']:.2f}",
    ]

    cheapest = stats["cheapest_book"]
    most_expensive = stats["most_expensive_book"]
    if cheapest:
        lines.append(
            f"Cheapest Book           : {cheapest['title']} (£{cheapest['price_gbp']:.2f}, {cheapest['category']})"
        )
    if most_expensive:
        lines.append(
            f"Most Expensive Book     : {most_expensive['title']} (£{most_expensive['price_gbp']:.2f}, {most_expensive['category']})"
        )

    lines.append("")
    lines.append("Category Breakdown:")
    for category, info in stats["category_breakdown"].items():
        lines.append(f"  - {category:<28} {info['count']:>3} books (avg £{info['average_price_gbp']:.2f})")

    covers_linked = sum(1 for r in records if r.get("local_image_path"))
    if covers_linked:
        lines.append("")
        lines.append(f"Top-Rated Cover Images  : {covers_linked} downloaded & linked in CSV/JSON")

    lines.append("=" * 64)
    return "\n".join(lines)


def print_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Print the formatted console summary and return computed analytics."""
    print(format_summary(records))
    return compute_analytics(records)
