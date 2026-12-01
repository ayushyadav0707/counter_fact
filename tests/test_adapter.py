import json
from types import SimpleNamespace

import httpx
import pytest

from counterfact.adapter import InferenceConfig, OpenAICompatibleAdapter
from counterfact.budget import Budget


class FakeTransportForTests(httpx.MockTransport):
    """Synthetic HTTP responses used only by adapter unit tests."""


def config(retries=0):
    return InferenceConfig("https://api.example/v1", "open-model", "test-secret", 1, retries)


def adapter_for(status, retries=0):
    return OpenAICompatibleAdapter(
        config(retries),
        transport=FakeTransportForTests(lambda request: httpx.Response(status)),
        sleep_fn=lambda _: None,
        jitter_fn=lambda: 0,
    )


@pytest.mark.parametrize(
    "status,error",
    [
        (401, "auth"),
        (403, "auth"),
        (408, "timeout"),
        (429, "rate_limit"),
        (500, "server"),
        (400, "bad_request"),
    ],
)
def test_http_error_classification(status, error):
    result = adapter_for(status).complete(b"png", "question")
    assert result["error_type"] == error
    assert not result["ok"]
    assert "test-secret" not in json.dumps(result)


def test_retry_count_is_bounded_and_counted_before_dispatch():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500)

    adapter = OpenAICompatibleAdapter(
        config(2),
        transport=FakeTransportForTests(handler),
        sleep_fn=lambda _: None,
        jitter_fn=lambda: 0,
    )
    result = adapter.complete(b"png", "question")
    assert len(calls) == result["attempts_used"] == 3


@pytest.mark.parametrize("header,waits", [(None, [5, 10]), ("12", [12, 12]), ("90", [])])
def test_server_backoff_honors_retry_after_within_wait_limit(header, waits):
    recorded_waits = []
    headers = {"Retry-After": header} if header is not None else {}
    adapter = OpenAICompatibleAdapter(
        config(2),
        transport=FakeTransportForTests(lambda request: httpx.Response(503, headers=headers)),
        sleep_fn=recorded_waits.append,
        jitter_fn=lambda: 0,
    )
    result = adapter.complete(b"png", "question")
    assert result["error_type"] == "server"
    assert result["attempts_used"] == len(waits) + 1
    assert recorded_waits == waits


def test_success_uses_fixed_prompt_image_data_url_and_zero_temperature():
    captured = {}

    def handler(request):
        captured["auth"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer": "A"}'}}]})

    result = OpenAICompatibleAdapter(config(), transport=FakeTransportForTests(handler)).complete(
        b"png", "Question"
    )
    assert result["ok"] is True
    assert result["raw_text"] == '{"answer": "A"}'
    assert captured["auth"] == "Bearer test-secret"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["messages"][0]["content"].startswith("Answer the question")
    image_url = captured["body"]["messages"][1]["content"][1]["image_url"]["url"]
    assert image_url.startswith("data:image/png;base64,")


def test_success_after_503_preserves_both_http_statuses_and_spaces_retries():
    responses = iter(
        [
            httpx.Response(503, headers={"Retry-After": "12"}),
            httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"A"}'}}]}),
        ]
    )
    waits = []
    adapter = OpenAICompatibleAdapter(
        config(1),
        transport=FakeTransportForTests(lambda _: next(responses)),
        sleep_fn=waits.append,
        jitter_fn=lambda: 0.6,
    )
    result = adapter.complete(b"png", "question")
    assert result["ok"] and result["http_status_counts"] == {"503": 1, "200": 1}
    assert result["error_counts"] == {"server": 1}
    assert waits == [15]


def test_timeout_and_network_failures_retry():
    for error_class, expected in ((httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "network")):
        calls = []

        def handler(request, error_type=error_class, request_log=calls):
            request_log.append(request)
            raise error_type("synthetic test error")

        adapter = OpenAICompatibleAdapter(
            config(1), transport=FakeTransportForTests(handler), sleep_fn=lambda _: None
        )
        result = adapter.complete(b"png", "question")
        assert result["error_type"] == expected
        assert result["attempts_used"] == len(calls) == 2


def test_overload_cooldown_spans_charts_and_resets_after_success(monkeypatch):
    now = 1000.0
    waits = []

    def wait(seconds):
        nonlocal now
        now += seconds
        waits.append(seconds)

    monkeypatch.setattr("counterfact.adapter.time", SimpleNamespace(monotonic=lambda: now))
    success = {"choices": [{"message": {"content": '{"answer":1}'}}]}
    statuses = iter([503, 503, 200, 503, 200])
    adapter = OpenAICompatibleAdapter(
        config(),
        transport=FakeTransportForTests(lambda _: httpx.Response(next(statuses), json=success)),
        sleep_fn=wait,
        jitter_fn=lambda: 0,
    )
    for chart in range(5):
        assert adapter.complete(b"png", str(chart))["attempts_used"] == 1
    assert waits == [5, 10, 5]


def test_long_retry_after_defers_next_chart_without_dispatch(monkeypatch):
    now = 1000.0
    monkeypatch.setattr("counterfact.adapter.time", SimpleNamespace(monotonic=lambda: now))
    waits = []
    adapter = OpenAICompatibleAdapter(
        config(),
        transport=FakeTransportForTests(
            lambda _: httpx.Response(503, headers={"Retry-After": "90"})
        ),
        sleep_fn=waits.append,
        jitter_fn=lambda: 0,
    )
    assert adapter.complete(b"png", "first")["http_status_counts"] == {"503": 1}
    deferred = adapter.complete(b"png", "second")
    assert deferred["attempts_used"] == 0 and not deferred["ok"]
    assert deferred["error_counts"] == deferred["http_status_counts"] == {}
    exhausted = adapter.complete(b"png", "empty budget", budget=Budget(0))
    assert exhausted["error_type"] == "budget" and exhausted["attempts_used"] == 0
    now += 70
    assert adapter.complete(b"png", "third")["attempts_used"] == 1
    assert waits == [20]


def test_adapter_rejects_more_than_two_retries():
    with pytest.raises(ValueError, match="MAX_RETRIES"):
        OpenAICompatibleAdapter(config(3))
