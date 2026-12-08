import base64

import httpx
import pytest

from pcgb_watch.notify import Button, ConsoleNotifier, NtfyNotifier, notifier_from_env


def test_ntfy_request():
    captured = []

    def handler(request):
        captured.append(request)
        return httpx.Response(200)

    notifier = NtfyNotifier("my-topic", client=httpx.Client(transport=httpx.MockTransport(handler)))
    notifier.send("New PCGB track day", "Body £650.00", url="https://example.test/e", priority="high")

    [request] = captured
    assert str(request.url) == "https://ntfy.sh/my-topic"
    assert request.headers["Title"] == "New PCGB track day"
    assert request.headers["Tags"] == "racing_car"
    assert request.headers["Priority"] == "high"
    assert request.headers["Click"] == "https://example.test/e"
    assert request.content.decode("utf-8") == "Body £650.00"


def test_ntfy_no_click_and_encoded_title():
    captured = []
    notifier = NtfyNotifier(
        "t", client=httpx.Client(transport=httpx.MockTransport(lambda r: captured.append(r) or httpx.Response(200)))
    )
    notifier.send("Price £650", "body")

    [request] = captured
    assert "Click" not in request.headers
    assert request.headers["Priority"] == "default"
    encoded = request.headers["Title"]
    assert encoded.startswith("=?UTF-8?B?")
    assert base64.b64decode(encoded[10:-2]).decode("utf-8") == "Price £650"


def test_ntfy_error_raises():
    notifier = NtfyNotifier("t", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    with pytest.raises(httpx.HTTPStatusError):
        notifier.send("x", "y")


def test_dry_run_prints(capsys):
    notifier = notifier_from_env({"DRY_RUN": "1", "NTFY_TOPIC": "ignored"})
    assert isinstance(notifier, ConsoleNotifier)
    notifier.send("Title", "Body", url="https://example.test")
    out = capsys.readouterr().out
    assert "Title: Title" in out and "Click: https://example.test" in out and "Body" in out


def test_missing_topic_exits():
    with pytest.raises(SystemExit):
        notifier_from_env({})


def test_topic_selects_ntfy():
    assert isinstance(notifier_from_env({"NTFY_TOPIC": "t"}), NtfyNotifier)


def capture_ntfy():
    captured = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: captured.append(r) or httpx.Response(200)))
    return NtfyNotifier("t", client=client), captured


def test_ntfy_booking_buttons():
    notifier, captured = capture_ntfy()
    notifier.send(
        "2 new PCGB track days",
        "body",
        buttons=[Button("Book 05 April", "https://example.test/a"), Button("Book 05 October", "https://example.test/b")],
    )

    assert captured[0].headers["Actions"] == (
        "view, Book 05 April, https://example.test/a; view, Book 05 October, https://example.test/b"
    )


def test_ntfy_buttons_limited_to_three_and_labels_cleaned():
    notifier, captured = capture_ntfy()
    buttons = [Button(f"Book {n}, £1; x", f"https://example.test/{n}") for n in range(5)]
    notifier.send("t", "b", buttons=buttons)

    actions = captured[0].headers["Actions"].split("; ")
    assert actions == [f"view, Book {n} 1 x, https://example.test/{n}" for n in range(3)]


def test_ntfy_no_actions_header_without_buttons():
    notifier, captured = capture_ntfy()
    notifier.send("t", "b")
    assert "Actions" not in captured[0].headers


def test_dry_run_prints_buttons(capsys):
    ConsoleNotifier().send("t", "b", buttons=[Button("Book 05 April", "https://example.test/a")])
    assert "Button: [Book 05 April] https://example.test/a" in capsys.readouterr().out
