"""Entry point: check the listing page once, update state and notify."""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from .fetch import Fetcher, FetchError, FetchResult
from .notify import Button, Notifier, notifier_from_env
from .parse import BASE_URL, LISTING_URL, Event, parse_event_date, parse_listing
from .state import State, empty_state, from_iso, load_state, save_state, to_iso

ALERT_INTERVAL = timedelta(hours=24)
DETAIL_DELAY_SECONDS = 2.0

log = logging.getLogger("pcgb_watch")


class PageFetcher(Protocol):
    def get(self, url: str, etag: str | None = None, last_modified: str | None = None) -> FetchResult: ...


class ListingError(Exception):
    """The listing page could not be read or contained no events."""


def _record(event: Event, event_date: str | None, now: str) -> dict:
    return {
        "title": event.title,
        "url": event.url,
        "price": event.price,
        "event_date": event_date,
        "first_seen": now,
        "last_seen": now,
    }


def _same_day(value: str | None, today: date) -> bool:
    stamp = from_iso(value)
    return stamp is not None and stamp.date() == today


def _is_past(event_date: str | None, today: date) -> bool:
    if not event_date:
        return False
    try:
        return date.fromisoformat(event_date) < today
    except ValueError:
        return False


def _mark_seen(record: dict, event: Event, now: datetime) -> None:
    """Refresh title and price, and last_seen at most once a day to keep the history quiet."""
    record["title"] = event.title
    record["price"] = event.price
    record["url"] = event.url
    if not _same_day(record.get("last_seen"), now.date()):
        record["last_seen"] = to_iso(now)


def _touch(state: State, now: datetime) -> None:
    """Update last_checked once a day, which gives one keep-alive commit a day."""
    if not _same_day(state.get("last_checked"), now.date()):
        state["last_checked"] = to_iso(now)


def _button_label(event: Event) -> str:
    """Label from the date part of the title, for example "Book 05 April"."""
    _, sep, tail = event.title.rpartition(" - ")
    return f"Book {tail.strip()}" if sep and tail.strip() else "Book"


def _format_event(event: Event, event_date: str | None) -> str:
    details = " | ".join(part for part in (event.price, event_date or "date not known") if part)
    return f"{event.title}\n{details}\n{event.url}"


class Watcher:
    def __init__(
        self,
        state_path: Path,
        fetcher: PageFetcher,
        notifier: Notifier,
        now: datetime | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.state_path = state_path
        self.fetcher = fetcher
        self.notifier = notifier
        self.now = now or datetime.now(timezone.utc)
        self.sleep = sleep

    def run(self) -> None:
        loaded = load_state(self.state_path)
        state = loaded if loaded is not None else empty_state()
        # A state file written only by a failed first run has never been seeded.
        first_run = loaded is None or state["last_checked"] is None

        try:
            result = self.fetcher.get(
                LISTING_URL,
                etag=state["http"]["etag"],
                last_modified=state["http"]["last_modified"],
            )
            if result.status == 304 and not first_run:
                log.info("Listing not modified (304)")
                self._healthy(state)
                _touch(state, self.now)
                self._save(state)
                return
            if result.status != 200:
                raise ListingError(f"Listing page returned HTTP {result.status}")
            events = parse_listing(result.text)
            if not events:
                raise ListingError("Listing page parsed zero events; the page layout may have changed")
        except Exception as exc:  # noqa: BLE001 - any failure here is reported by the canary
            log.exception("Check failed")
            self._failure(state, str(exc) if isinstance(exc, (ListingError, FetchError)) else repr(exc))
            return

        log.info("Listing has %d events", len(events))
        state["http"] = {"etag": result.etag, "last_modified": result.last_modified}
        self._healthy(state)

        if first_run:
            self._seed(state, events)
        else:
            self._compare(state, events)
        _touch(state, self.now)
        self._save(state)

    def _seed(self, state: State, events: list[Event]) -> None:
        now = to_iso(self.now)
        for event in events:
            state["events"][event.key] = _record(event, self._event_date(event), now)
        titles = "\n".join(f"- {e.title}" for e in events)
        self.notifier.send(
            "PCGB watcher initialised",
            f"Watcher initialised, {len(events)} events tracked.\n{titles}",
            priority="default",
        )

    def _compare(self, state: State, events: list[Event]) -> None:
        today = self.now.date()
        new: list[tuple[Event, str | None]] = []
        for event in events:
            record = state["events"].get(event.key)
            if record is None:
                new.append((event, self._event_date(event)))
            elif _is_past(record.get("event_date"), today):
                # The stored event has happened but the slug is listed again. It is a new
                # event only if the detail page now shows a different date; otherwise the
                # old listing is simply still up.
                event_date = self._event_date(event)
                if event_date is not None and event_date != record["event_date"]:
                    log.info("Slug reused for a new date: %s", event.key)
                    new.append((event, event_date))
                else:
                    _mark_seen(record, event, self.now)
            else:
                _mark_seen(record, event, self.now)

        if not new:
            log.info("No new events")
            return

        title = "New PCGB track day" if len(new) == 1 else f"{len(new)} new PCGB track days"
        body = "\n\n".join(_format_event(e, d) for e, d in new)
        click = new[0][0].url if len(new) == 1 else None
        buttons = [Button(_button_label(e), e.url) for e, _ in new]
        # Notify before recording, so a failed send is retried on the next run.
        self.notifier.send(title, body, url=click, priority="high", buttons=buttons)
        now = to_iso(self.now)
        for event, event_date in new:
            state["events"][event.key] = _record(event, event_date, now)
        log.info("Notified %d new events", len(new))

    def _event_date(self, event: Event) -> str | None:
        # The site redirects mixed-case event links to the lower-case path, which is
        # the event key, so request that path directly and skip the redirect.
        url = BASE_URL + event.key
        self.sleep(DETAIL_DELAY_SECONDS)
        try:
            result = self.fetcher.get(url)
        except FetchError as exc:
            log.warning("Could not fetch detail page %s: %s", url, exc)
            return None
        if result.status != 200:
            log.warning("Detail page %s returned HTTP %d", url, result.status)
            return None
        return parse_event_date(result.text)

    def _healthy(self, state: State) -> None:
        state["health"] = {"failing_since": None, "last_alert": None}

    def _failure(self, state: State, reason: str) -> None:
        health = state["health"]
        if health["failing_since"] is None:
            health["failing_since"] = to_iso(self.now)
            alert = True
        else:
            last_alert = from_iso(health["last_alert"])
            alert = last_alert is None or self.now - last_alert >= ALERT_INTERVAL
        if alert:
            self.notifier.send(
                "PCGB watcher: check failing",
                f"{reason}\nFailing since {health['failing_since']}.\n{LISTING_URL}",
                url=LISTING_URL,
                priority="default",
            )
            health["last_alert"] = to_iso(self.now)
        else:
            log.info("Failure alert suppressed (last alert %s)", health["last_alert"])
        self._save(state)

    def _save(self, state: State) -> None:
        changed = save_state(self.state_path, state)
        log.info("State %s", "updated" if changed else "unchanged")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    state_path = Path(os.environ.get("STATE_PATH", "state.json"))
    notifier = notifier_from_env()
    with Fetcher() as fetcher:
        Watcher(state_path, fetcher, notifier).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
