import httpx
import pytest

from pcgb_watch.fetch import USER_AGENT, Fetcher, FetchError


def make_fetcher(handler, sleeps):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Fetcher(client=client, sleep=sleeps.append)


def test_sends_user_agent_and_conditional_headers():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(304)

    result = make_fetcher(handler, []).get("https://example.test/", etag='"abc"', last_modified="Tue, 08 Dec 2026 10:00:00 GMT")

    assert result.status == 304
    assert seen["user-agent"] == USER_AGENT
    assert seen["if-none-match"] == '"abc"'
    assert seen["if-modified-since"] == "Tue, 08 Dec 2026 10:00:00 GMT"


def test_no_conditional_headers_without_validators():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, text="ok", headers={"ETag": '"v1"', "Last-Modified": "x"})

    result = make_fetcher(handler, []).get("https://example.test/")

    assert "if-none-match" not in seen and "if-modified-since" not in seen
    assert (result.status, result.text, result.etag, result.last_modified) == (200, "ok", '"v1"', "x")


def test_retries_then_succeeds():
    responses = iter([httpx.Response(503), httpx.Response(200, text="ok")])
    sleeps = []

    result = make_fetcher(lambda request: next(responses), sleeps).get("https://example.test/")

    assert result.status == 200
    assert sleeps == [5.0]


def test_gives_up_after_two_retries():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("boom")

    with pytest.raises(FetchError, match="ConnectError"):
        make_fetcher(handler, sleeps).get("https://example.test/")
    assert len(calls) == 3
    assert sleeps == [5.0, 10.0]


def test_client_errors_are_returned_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404)

    assert make_fetcher(handler, []).get("https://example.test/").status == 404
    assert len(calls) == 1
