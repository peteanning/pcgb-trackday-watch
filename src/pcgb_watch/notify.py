"""Notification channels.

Every channel implements the same small interface, ``send(title, body, url, priority)``,
so another service (for example Pushover or Telegram) can be added as a new class and
selected in ``notifier_from_env``.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Mapping
from typing import Protocol

import httpx

from .fetch import USER_AGENT


class Notifier(Protocol):
    def send(self, title: str, body: str, url: str | None = None, priority: str = "default") -> None: ...


def _header_value(value: str) -> str:
    """HTTP headers must be ASCII; ntfy accepts RFC 2047 encoded words for anything else."""
    try:
        value.encode("ascii")
        return value
    except UnicodeEncodeError:
        return "=?UTF-8?B?" + base64.b64encode(value.encode("utf-8")).decode("ascii") + "?="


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

    def send(self, title: str, body: str, url: str | None = None, priority: str = "default") -> None:
        headers = {
            "User-Agent": USER_AGENT,
            "Title": _header_value(title),
            "Tags": self._tags,
            "Priority": priority,
        }
        if url:
            headers["Click"] = url
        response = self._client.post(self._url, content=body.encode("utf-8"), headers=headers)
        response.raise_for_status()


class ConsoleNotifier:
    """Prints notifications instead of sending them (DRY_RUN=1)."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str | None]] = []

    def send(self, title: str, body: str, url: str | None = None, priority: str = "default") -> None:
        self.sent.append({"title": title, "body": body, "url": url, "priority": priority})
        print(f"--- notification (priority={priority}) ---")
        print(f"Title: {title}")
        if url:
            print(f"Click: {url}")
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
