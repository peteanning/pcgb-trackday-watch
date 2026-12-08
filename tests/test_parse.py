import pytest

from pcgb_watch.parse import event_key, normalise_path, parse_event_date, parse_listing

APRIL = "/shop/tickets/all-track-days/silverstone-track-day-05-april"
OCTOBER = "/shop/tickets/all-track-days/silverstone-track-day-05-october"


def test_listing_fixture_events(listing_html):
    events = parse_listing(listing_html)

    assert [e.key for e in events] == [APRIL, OCTOBER]
    april = events[0]
    assert april.title == "Silverstone GP Circuit Track Day - 05 April"
    assert april.price == "£650.00"
    assert april.url == "https://www.porscheclubgb.com/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April"
    assert april.path == "/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April"
    assert events[1].title == "Silverstone GP Circuit Track Day - 05 October"
    assert events[1].price == "£650.00"


def test_basket_price_is_never_used():
    # One card only, so walking up the tree never meets a second event link.
    html = """
    <html><body>
      <div class="header"><span class="PriceTotal">£0.00</span></div>
      <div class="card"><a href="/Shop/Tickets/All-Track-Days/Brands-Hatch-01-May/">Brands Hatch</a></div>
      <div class="card2">
        <a href="/Shop/Tickets/All-Track-Days/Donington-02-June?x=1"><img alt=""></a>
        <h6><a title="Donington" href="/Shop/Tickets/All-Track-Days/Donington-02-June">Donington Park</a></h6>
        <p><span>£1,250.00</span></p>
      </div>
    </body></html>
    """
    events = {e.key: e for e in parse_listing(html)}

    assert events["/shop/tickets/all-track-days/brands-hatch-01-may"].price is None
    donington = events["/shop/tickets/all-track-days/donington-02-june"]
    assert donington.price == "£1,250.00"
    assert donington.title == "Donington Park"


def test_title_falls_back_to_title_attribute():
    html = '<div><a title="Oulton Park" href="/shop/tickets/all-track-days/oulton-01-july"><img></a> £99.00</div>'
    [event] = parse_listing(html)
    assert event.title == "Oulton Park"
    assert event.price == "£99.00"


def test_non_event_links_are_ignored():
    html = """
    <a href="/shop/tickets/all-track-days">All Trackdays</a>
    <a href="/shop/tickets/all-track-days/">All Trackdays</a>
    <a href="/shop/tickets">Tickets</a>
    <a href="https://example.com/shop/tickets/all-track-days/fake">Elsewhere</a>
    <a href="/shop/tickets/all-track-days/a/b">Too deep</a>
    """
    assert parse_listing(html) == []


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April", APRIL),
        ("/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April/", APRIL),
        ("/Shop/Tickets/All-Track-Days/Silverstone-Track-Day-05-April?utm=x#top", APRIL),
        ("https://www.porscheclubgb.com/SHOP/tickets/all-track-days/Silverstone-Track-Day-05-April", APRIL),
    ],
)
def test_normalise_path(href, expected):
    assert normalise_path(href) == expected
    assert event_key(href) == expected


def test_detail_fixture_date(detail_html):
    assert parse_event_date(detail_html) == "2027-04-05"


def test_detail_date_missing():
    assert parse_event_date("<html><body><p>No date here</p></body></html>") is None


def test_detail_date_abbreviated_month():
    assert parse_event_date("<p><strong>Date: </strong>5 Sept 2027</p>") == "2027-09-05"
    assert parse_event_date("<p><strong>Date: </strong>5 Sep 2027</p>") == "2027-09-05"
