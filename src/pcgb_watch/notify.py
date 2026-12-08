"""Notification channels.

Every channel implements the same small interface,
``send(title, body, url, priority, buttons)``, so another service (for example
Pushover or Telegram) can be added as a new class and selected in ``notifier_from_env``.
"""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from .fetch import USER_AGENT


MAX_NTFY_BUTTONS = 3  # ntfy shows at most 3 action buttons on a notification


@dataclass(frozen=True)
class Button:
    """A link button on a notification. Channels without buttons may ignore it."""

    label: str
    url: str


class Notifier(Protocol):
    def send(
        self,
        title: str,
        body: str,
        url: str | None = None,
        priority: str = "default",
        buttons: Sequence[Button] = (),
    ) -> None: ...


def _header_value(value: str) -> str:
    """HTTP headers must be ASCII; ntfy accepts RFC 2047 encoded words for anything else."""
    try:
        value.encode("ascii")
        return value
    except UnicodeEncodeError:
        return "=?UTF-8?B?" + base64.b64encode(value.encode("utf-8")).decode("ascii") + "?="


def _actions_header(buttons: Sequence[Button]) -> str:
    """Build ntfy's short-form Actions header: "view, <label>, <url>; ...".

    Commas and semicolons separate fields and actions in this format, and headers
    must be ASCII, so labels lose those characters.
    """
    actions = []
    for button in buttons[:MAX_NTFY_BUTTONS]:
        label = re.sub(r"[^\x20-\x7e]|[,;]", "", button.label).strip() or "Open"
        actions.append(f"view, {label}, {button.url}")
    return "; ".join(actions)


class NtfyNotifier:
    def __init__(
        self,
        topic: str,
        server: str = "https://ntfy.sh",
        tags: str = "racing_car",
        client: httpx.Client | None = None,
    ) -> None:
        self._url = f"{server.rstrip('/')}/{topic}"
        self._tags = tags
        self._client = client or httpx.Client(timeout=20.0)

    def send(
        self,
        title: str,
        body: str,
        url: str | None = None,
        priority: str = "default",
        buttons: Sequence[Button] = (),
    ) -> None:
        headers = {
            "User-Agent": USER_AGENT,
            "Title": _header_value(title),
            "Tags": self._tags,
            "Priority": priority,
        }
        if url:
            headers["Click"] = url
        if buttons:
            headers["Actions"] = _actions_header(buttons)
        response = self._client.post(self._url, content=body.encode("utf-8"), headers=headers)
        response.raise_for_status()


class ConsoleNotifier:
    """Prints notifications instead of sending them (DRY_RUN=1)."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(
        self,
        title: str,
        body: str,
        url: str | None = None,
        priority: str = "default",
        buttons: Sequence[Button] = (),
    ) -> None:
        self.sent.append(
            {"title": title, "body": body, "url": url, "priority": priority, "buttons": list(buttons)}
        )
        print(f"--- notification (priority={priority}) ---")
        print(f"Title: {title}")
        if url:
            print(f"Click: {url}")
        for button in buttons:
            print(f"Button: [{button.label}] {button.url}")
        print(body)
        print("---")


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def notifier_from_env(env: Mapping[str, str] | None = None) -> Notifier:
    env = os.environ if env is None else env
    if _truthy(env.get("DRY_RUN")):
        return ConsoleNotifier()
    topic = (env.get("NTFY_TOPIC") or "").strip()
    if not topic:
        raise SystemExit("NTFY_TOPIC is not set. Set it, or use DRY_RUN=1 to print notifications.")
    return NtfyNotifier(topic, server=env.get("NTFY_SERVER") or "https://ntfy.sh")
