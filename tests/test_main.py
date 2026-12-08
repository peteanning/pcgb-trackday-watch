import json
from datetime import datetime, timedelta, timezone

import pytest

from pcgb_watch.fetch import FetchError, FetchResult
from pcgb_watch.main import Watcher
from pcgb_watch.notify import Button, ConsoleNotifier
from pcgb_watch.parse import LISTING_URL

APRIL = "/shop/tickets/all-track-days/silverstone-track-day-05-april"
OCTOBER = "/shop/tickets/all-track-days/silverstone-track-day-05-october"
APRIL_URL = "https://www.porscheclubgb.com/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April"
OCTOBER_URL = "https://www.porscheclubgb.com/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-October"
# Detail pages are requested at the lower-case path, which the site serves without a redirect.
APRIL_DETAIL = "https://www.porscheclubgb.com" + APRIL
OCTOBER_DETAIL = "https://www.porscheclubgb.com" + OCTOBER
T0 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, etag=None, last_modified=None):
        self.calls.append((url, etag, last_modified))
        page = self.pages[url]
        if isinstance(page, Exception):
            raise page
        return page


@pytest.fixture
def pages(listing_html, detail_html):
    return {
        LISTING_URL: FetchResult(200, listing_html),
        APRIL_DETAIL: FetchResult(200, detail_html),
        OCTOBER_DETAIL: FetchResult(200, detail_html.replace("05 April 2027", "05 October 2027")),
    }


@pytest.fixture
def state_path(tmp_path):
    return tmp_path / "state.json"


def run(state_path, pages, now=T0):
    fetcher = FakeFetcher(pages)
    notifier = ConsoleNotifier()
    Watcher(state_path, fetcher, notifier, now=now, sleep=lambda s: None).run()
    return notifier.sent, fetcher


def read(state_path):
    return json.loads(state_path.read_text(encoding="utf-8"))


def seed(state_path, pages):
    sent, _ = run(state_path, pages)
    assert len(sent) == 1
    return read(state_path)


def test_first_run_seeds_without_new_event_notification(state_path, pages):
    sent, fetcher = run(state_path, pages)

    assert len(sent) == 1
    assert sent[0]["title"] == "PCGB watcher initialised"
    assert "Watcher initialised, 2 events tracked." in sent[0]["body"]
    assert sent[0]["priority"] == "default"
    assert sent[0]["buttons"] == []
    state = read(state_path)
    assert set(state["events"]) == {APRIL, OCTOBER}
    assert state["events"][APRIL] == {
        "title": "Silverstone GP Circuit Track Day - 05 April",
        "url": APRIL_URL,
        "price": "£650.00",
        "event_date": "2027-04-05",
        "first_seen": "2026-12-08T10:00:00Z",
        "last_seen": "2026-12-08T10:00:00Z",
    }
    assert state["events"][OCTOBER]["event_date"] == "2027-10-05"
    assert state["last_checked"] == "2026-12-08T10:00:00Z"
    assert [c[0] for c in fetcher.calls] == [LISTING_URL, APRIL_DETAIL, OCTOBER_DETAIL]


def test_second_run_reports_no_changes(state_path, pages):
    seed(state_path, pages)
    before = state_path.read_text(encoding="utf-8")

    sent, fetcher = run(state_path, pages, T0 + timedelta(minutes=30))

    assert sent == []
    assert [c[0] for c in fetcher.calls] == [LISTING_URL]  # no detail fetches for known events
    assert state_path.read_text(encoding="utf-8") == before  # no commit within the same day


def test_new_event_detected(state_path, pages):
    state = seed(state_path, pages)
    del state["events"][OCTOBER]
    state_path.write_text(json.dumps(state), encoding="utf-8")

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert len(sent) == 1
    note = sent[0]
    assert note["title"] == "New PCGB track day"
    assert note["priority"] == "high"
    assert note["url"] == OCTOBER_URL
    assert note["buttons"] == [Button("Book 05 October", OCTOBER_URL)]
    assert "Silverstone GP Circuit Track Day - 05 October" in note["body"]
    assert "£650.00 | 2027-10-05" in note["body"]
    record = read(state_path)["events"][OCTOBER]
    assert record["first_seen"] == "2026-12-08T11:00:00Z"
    assert record["event_date"] == "2027-10-05"


def test_several_new_events_share_one_notification_without_click(state_path, pages):
    state = seed(state_path, pages)
    state["events"] = {}
    state_path.write_text(json.dumps(state), encoding="utf-8")

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert len(sent) == 1
    assert sent[0]["title"] == "2 new PCGB track days"
    assert sent[0]["url"] is None
    assert sent[0]["buttons"] == [Button("Book 05 April", APRIL_URL), Button("Book 05 October", OCTOBER_URL)]


def test_detail_failure_still_notifies_without_date(state_path, pages):
    state = seed(state_path, pages)
    del state["events"][OCTOBER]
    state_path.write_text(json.dumps(state), encoding="utf-8")
    pages[OCTOBER_DETAIL] = FetchError("timeout")

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert "date not known" in sent[0]["body"]
    assert read(state_path)["events"][OCTOBER]["event_date"] is None


def test_slug_reuse_after_date_has_passed(state_path, pages):
    seed(state_path, pages)
    later = datetime(2027, 4, 20, 10, 0, tzinfo=timezone.utc)
    pages[APRIL_DETAIL] = FetchResult(200, pages[APRIL_DETAIL].text.replace("05 April 2027", "05 April 2028"))

    sent, _ = run(state_path, pages, later)

    assert len(sent) == 1
    assert sent[0]["url"] == APRIL_URL
    assert "2028-04-05" in sent[0]["body"]
    record = read(state_path)["events"][APRIL]
    assert record["event_date"] == "2028-04-05"
    assert record["first_seen"] == "2027-04-20T10:00:00Z"


def test_past_event_still_listed_is_not_new(state_path, pages):
    seed(state_path, pages)
    later = datetime(2027, 4, 6, 10, 0, tzinfo=timezone.utc)

    sent, _ = run(state_path, pages, later)

    assert sent == []
    record = read(state_path)["events"][APRIL]
    assert record["event_date"] == "2027-04-05"
    assert record["first_seen"] == "2026-12-08T10:00:00Z"
    assert record["last_seen"] == "2027-04-06T10:00:00Z"


def test_removed_event_is_kept(state_path, pages, listing_html):
    seed(state_path, pages)
    start = listing_html.index('<div id="p_lt_ctl04_PCGBProductListing1_rptProduct_ctl01_pnlProduct"')
    end = listing_html.index('<div class="PaginationAndSort PaginationBottom">')
    pages[LISTING_URL] = FetchResult(200, listing_html[:start] + listing_html[end:])

    sent, _ = run(state_path, pages, T0 + timedelta(days=1))

    assert sent == []
    state = read(state_path)
    assert state["events"][OCTOBER]["last_seen"] == "2026-12-08T10:00:00Z"
    assert state["events"][APRIL]["last_seen"] == "2026-12-09T10:00:00Z"


def test_zero_events_triggers_canary(state_path, pages):
    seed(state_path, pages)
    pages[LISTING_URL] = FetchResult(200, "<html><body>Maintenance</body></html>")

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert len(sent) == 1
    assert sent[0]["title"] == "PCGB watcher: check failing"
    assert "zero events" in sent[0]["body"]
    assert sent[0]["priority"] == "default"
    state = read(state_path)
    assert state["health"] == {"failing_since": "2026-12-08T11:00:00Z", "last_alert": "2026-12-08T11:00:00Z"}
    assert set(state["events"]) == {APRIL, OCTOBER}


@pytest.mark.parametrize("failure", [FetchResult(503, "busy"), FetchResult(404, "gone"), FetchError("ConnectError")])
def test_fetch_failures_trigger_canary(state_path, pages, failure):
    seed(state_path, pages)
    pages[LISTING_URL] = failure

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert [s["title"] for s in sent] == ["PCGB watcher: check failing"]


def test_canary_suppressed_within_24_hours_then_repeats(state_path, pages, listing_html):
    seed(state_path, pages)
    pages[LISTING_URL] = FetchResult(500, "")

    assert len(run(state_path, pages, T0 + timedelta(hours=1))[0]) == 1
    assert run(state_path, pages, T0 + timedelta(hours=2))[0] == []
    assert run(state_path, pages, T0 + timedelta(hours=24, minutes=59))[0] == []
    again, _ = run(state_path, pages, T0 + timedelta(hours=25))
    assert len(again) == 1
    assert "Failing since 2026-12-08T11:00:00Z" in again[0]["body"]
    assert read(state_path)["health"]["last_alert"] == "2026-12-09T11:00:00Z"

    pages[LISTING_URL] = FetchResult(200, listing_html)
    assert run(state_path, pages, T0 + timedelta(hours=26))[0] == []
    assert read(state_path)["health"] == {"failing_since": None, "last_alert": None}


def test_failure_on_first_run_does_not_seed(state_path, pages):
    real_listing = pages[LISTING_URL]
    pages[LISTING_URL] = FetchError("ConnectError")

    sent, _ = run(state_path, pages)
    assert [s["title"] for s in sent] == ["PCGB watcher: check failing"]
    assert read(state_path)["events"] == {}

    pages[LISTING_URL] = real_listing
    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))
    assert [s["title"] for s in sent] == ["PCGB watcher initialised"]


def test_304_is_no_change(state_path, pages, listing_html):
    pages[LISTING_URL] = FetchResult(200, listing_html, etag='"v1"', last_modified="Tue, 08 Dec 2026 10:00:00 GMT")
    seed(state_path, pages)
    assert read(state_path)["http"] == {"etag": '"v1"', "last_modified": "Tue, 08 Dec 2026 10:00:00 GMT"}

    pages[LISTING_URL] = FetchResult(304, "")
    sent, fetcher = run(state_path, pages, T0 + timedelta(days=1))

    assert sent == []
    assert fetcher.calls == [(LISTING_URL, '"v1"', "Tue, 08 Dec 2026 10:00:00 GMT")]
    state = read(state_path)
    assert state["http"]["etag"] == '"v1"'
    assert set(state["events"]) == {APRIL, OCTOBER}
    assert state["last_checked"] == "2026-12-09T10:00:00Z"


def test_304_clears_failure(state_path, pages):
    pages[LISTING_URL] = FetchResult(200, pages[LISTING_URL].text, etag='"v1"')
    seed(state_path, pages)
    pages[LISTING_URL] = FetchResult(500, "")
    run(state_path, pages, T0 + timedelta(hours=1))
    pages[LISTING_URL] = FetchResult(304, "")

    assert run(state_path, pages, T0 + timedelta(hours=2))[0] == []
    assert read(state_path)["health"]["failing_since"] is None


def test_last_checked_updates_once_a_day(state_path, pages):
    seed(state_path, pages)
    run(state_path, pages, T0 + timedelta(hours=13))
    assert read(state_path)["last_checked"] == "2026-12-08T10:00:00Z"
    run(state_path, pages, T0 + timedelta(hours=14))  # 00:00 on 9 December
    assert read(state_path)["last_checked"] == "2026-12-09T00:00:00Z"


def test_button_label_without_date_in_title(state_path, pages):
    state = seed(state_path, pages)
    del state["events"][OCTOBER]
    state_path.write_text(json.dumps(state), encoding="utf-8")
    pages[LISTING_URL] = FetchResult(200, pages[LISTING_URL].text.replace(
        "Silverstone GP Circuit Track Day - 05 October", "Silverstone Autumn Track Day"))

    sent, _ = run(state_path, pages, T0 + timedelta(hours=1))

    assert sent[0]["buttons"] == [Button("Book", OCTOBER_URL)]
