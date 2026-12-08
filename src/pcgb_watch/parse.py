"""Pure HTML parsing for the listing and event detail pages.

Nothing in this module does any I/O, so it can be tested against saved fixtures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser, LexborNode as Node

BASE_URL = "https://www.porscheclubgb.com"
LISTING_URL = f"{BASE_URL}/shop/tickets/all-track-days"
EVENT_PREFIX = "/shop/tickets/all-track-days/"
SITE_HOSTS = {"www.porscheclubgb.com", "porscheclubgb.com"}

PRICE_RE = re.compile(r"£\s?\d[\d,]*(?:\.\d{2})?")
DATE_RE = re.compile(r"Date:\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})")


@dataclass(frozen=True)
class Event:
    key: str
    url: str
    path: str
    title: str
    price: str | None


def normalise_path(href: str, base_url: str = BASE_URL) -> str | None:
    """Return the lower-case path of a link, without query string or trailing slash.

    Returns None for links that point to another site.
    """
    parts = urlsplit(urljoin(base_url + "/", href.strip()))
    if parts.netloc and parts.netloc.lower() not in SITE_HOSTS:
        return None
    return parts.path.lower().rstrip("/")


def event_key(href: str, base_url: str = BASE_URL) -> str | None:
    """Return the event key for a link to an event page, or None for any other link."""
    path = normalise_path(href, base_url)
    if not path or not path.startswith(EVENT_PREFIX):
        return None
    slug = path[len(EVENT_PREFIX):]
    if not slug or "/" in slug:
        return None
    return path


def _clean(text: str | None) -> str:
    return " ".join(text.split()) if text else ""


def _find_price(link: Node, base_url: str) -> str | None:
    """Find the price in the smallest element around the link that shows one.

    Stops if an element contains links to more than one event, so a price is
    never taken from a neighbouring card or from the basket in the page header.
    """
    node = link.parent
    while node is not None and node.tag not in ("body", "html"):
        keys = {event_key(a.attributes.get("href") or "", base_url) for a in node.css("a[href]")}
        keys.discard(None)
        if len(keys) > 1:
            return None
        match = PRICE_RE.search(node.text(separator=" "))
        if match:
            return match.group(0).replace(" ", "")
        node = node.parent
    return None


def parse_listing(html: str, base_url: str = BASE_URL) -> list[Event]:
    """Extract every event linked from the listing page, in page order."""
    tree = HTMLParser(html)
    links: dict[str, list[Node]] = {}
    for a in tree.css("a[href]"):
        key = event_key(a.attributes.get("href") or "", base_url)
        if key:
            links.setdefault(key, []).append(a)

    events = []
    for key, nodes in links.items():
        url = urljoin(base_url + "/", nodes[0].attributes["href"].strip())
        url = urlsplit(url)._replace(fragment="").geturl()
        title = (
            next((t for n in nodes if (t := _clean(n.text()))), "")
            or next((t for n in nodes if (t := _clean(n.attributes.get("title")))), "")
            or key.rsplit("/", 1)[-1]
        )
        price = next((p for n in nodes if (p := _find_price(n, base_url))), None)
        events.append(Event(key=key, url=url, path=urlsplit(url).path, title=title, price=price))
    return events


def parse_event_date(html: str) -> str | None:
    """Return the event date from a detail page as YYYY-MM-DD, or None if not shown."""
    tree = HTMLParser(html)
    root = tree.body or tree.root
    if root is None:
        return None
    for match in DATE_RE.finditer(root.text(separator=" ")):
        value = " ".join(match.group(1).split())
        value = re.sub(r"\bSept\b", "Sep", value, flags=re.IGNORECASE)
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(value, fmt).date().isoformat()
            except ValueError:
                continue
    return None
