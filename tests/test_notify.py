import base64

import httpx
import pytest

from pcgb_watch.notify import ConsoleNotifier, NtfyNotifier, notifier_from_env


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
