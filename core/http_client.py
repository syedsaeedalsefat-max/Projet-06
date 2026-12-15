"""Fault-tolerant HTTP client with realistic headers, jitter delay, and exponential backoff."""

from __future__ import annotations

import logging
import random
import time
from typing import Iterable, Optional

import requests
from requests import Response, Session
from requests.exceptions import RequestException, Timeout

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

DEFAULT_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0",
)


class HttpClient:
    """HTTP client supporting jitter delays, realistic headers, and exponential backoff retries."""

    def __init__(
        self,
        max_retries: int = 3,
        backoff_base: float = 1.5,
        timeout: float = 15.0,
        jitter_range: tuple[float, float] = (1.0, 2.5),
        retry_statuses: Iterable[int] = RETRYABLE_STATUS_CODES,
        session: Optional[Session] = None,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if jitter_range[0] < 0 or jitter_range[1] < jitter_range[0]:
            raise ValueError("jitter_range must be a valid (min, max) tuple with 0 <= min <= max")

        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.timeout = timeout
        self.jitter_range = jitter_range
        self.retry_statuses = frozenset(retry_statuses)
        self.session = session or requests.Session()
        self._has_made_request = False

        self.session.headers.update(
            {
                "User-Agent": random.choice(DEFAULT_USER_AGENTS),
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate",
                "Referer": "http://books.toscrape.com/",
                "Connection": "keep-alive",
            }
        )

    def _sleep_jitter(self) -> None:
        """Sleep for a randomized jitter interval between requests."""
        min_delay, max_delay = self.jitter_range
        if max_delay <= 0:
            return
        delay = random.uniform(min_delay, max_delay)
        logger.debug("Sleeping %.2fs (jitter) before request", delay)
        time.sleep(delay)

    def _compute_backoff(self, attempt: int, response: Optional[Response] = None) -> float:
        """Compute exponential backoff delay, honoring Retry-After when provided."""
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    return max(0.0, float(retry_after))
                except ValueError:
                    pass
        return self.backoff_base * (2**attempt) + random.uniform(0.1, 0.75)

    def get(
        self,
        url: str,
        referer: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> Response:
        """Fetch a URL with jitter throttling and exponential backoff retries.

        Retries up to `max_retries` times on RequestException, timeouts, rate limits (429),
        and gateway errors (500, 502, 503, 504).
        """
        if self._has_made_request:
            self._sleep_jitter()
        self._has_made_request = True

        headers: dict[str, str] = {}
        if referer:
            headers["Referer"] = referer

        request_timeout = timeout if timeout is not None else self.timeout
        last_exception: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(
                    url,
                    headers=headers or None,
                    timeout=request_timeout,
                )

                if response.status_code in self.retry_statuses:
                    last_exception = requests.HTTPError(
                        f"HTTP {response.status_code} for {url}",
                        response=response,
                    )
                    if attempt < self.max_retries:
                        wait_time = self._compute_backoff(attempt, response=response)
                        logger.warning(
                            "Retryable status %d for %s (attempt %d/%d); backing off %.2fs",
                            response.status_code,
                            url,
                            attempt + 1,
                            self.max_retries + 1,
                            wait_time,
                        )
                        time.sleep(wait_time)
                        continue
                    response.raise_for_status()

                response.raise_for_status()
                return response

            except (Timeout, RequestException) as exc:
                last_exception = exc
                if attempt < self.max_retries:
                    wait_time = self._compute_backoff(attempt)
                    logger.warning(
                        "Request error for %s (%s) on attempt %d/%d; backing off %.2fs",
                        url,
                        exc,
                        attempt + 1,
                        self.max_retries + 1,
                        wait_time,
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(
                        "Exhausted %d retries for %s: %s",
                        self.max_retries,
                        url,
                        exc,
                    )
                    raise

        if last_exception is not None:
            raise last_exception
        raise RuntimeError(f"Unexpected retry termination for {url}")
