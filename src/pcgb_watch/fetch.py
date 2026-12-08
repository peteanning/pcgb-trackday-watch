"""HTTP fetching with an honest User-Agent, a timeout, retries and conditional requests."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

USER_AGENT = "pcgb-trackday-watch/1.0 (+https://github.com/peteanning/pcgb-trackday-watch)"
TIMEOUT_SECONDS = 20.0
RETRIES = 2
BACKOFF_SECONDS = 5.0

log = logging.getLogger(__name__)


class FetchError(Exception):
    """The request failed after all retries."""


@dataclass(frozen=True)
class FetchResult:
    status: int
    text: str
    etag: str | None = None
    last_modified: str | None = None


class Fetcher:
    def __init__(
        self,
        client: httpx.Client | None = None,
        retries: int = RETRIES,
        backoff: float = BACKOFF_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client or httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=True)
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep

    def get(self, url: str, etag: str | None = None, last_modified: str | None = None) -> FetchResult:
        """GET a page. Retries on network errors, 429 and 5xx; returns any other status."""
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        error = "no attempt made"
        for attempt in range(self._retries + 1):
            if attempt:
                delay = self._backoff * 2 ** (attempt - 1)
                log.info("Retrying %s in %.0f s (%s)", url, delay, error)
                self._sleep(delay)
            # The site sets session cookies; we never need them, so never send them back.
            self._client.cookies.clear()
            try:
                response = self._client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                error = f"{type(exc).__name__}: {exc}"
                continue
            if response.status_code == 429 or response.status_code >= 500:
                error = f"HTTP {response.status_code}"
                continue
            return FetchResult(
                status=response.status_code,
                text=response.text,
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
            )
        raise FetchError(f"{url}: {error}")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
