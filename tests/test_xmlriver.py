import json
import urllib.parse

import pytest

from niche import xmlriver as xr


def make_client(responses, **kw):
    calls, sleeps = [], []
    queue = list(responses)

    def fetch(url):
        calls.append(url)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client = xr.Client("u1", "k1", fetch=fetch, sleep=sleeps.append, **kw)
    return client, calls, sleeps


def test_task_validation_and_key_stability():
    t1 = xr.Task("serp", "ремонт кофемашин", {"device": "phone"})
    t2 = xr.Task("serp", "ремонт кофемашин", {"device": "phone"})
    assert t1.key == t2.key
    assert t1.key != xr.Task("serp", "ремонт кофемашин").key
    assert xr.Task.from_dict(t1.to_dict()) == t1
    with pytest.raises(ValueError):
        xr.Task("unknown", "x")
    with pytest.raises(ValueError):
        xr.Task("serp", "   ")


def test_build_url_encodes_query_and_applies_defaults():
    url = xr.build_url(xr.Task("wordstat_words", "a & b"), "u", "k")
    parsed = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(parsed.query)
    assert parsed.path == "/wordstat/new/json"
    assert qs["query"] == ["a & b"] and "%26" in url
    assert qs["regions"] == ["213"] and qs["pagetype"] == ["words"]
    assert qs["user"] == ["u"] and qs["key"] == ["k"]


def test_build_url_task_params_override_defaults():
    url = xr.build_url(xr.Task("serp", "x", {"device": "mobile", "additional": "y_topads"}), "u", "k")
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert qs["device"] == ["mobile"] and qs["additional"] == ["y_topads"] and qs["lr"] == ["213"]


@pytest.mark.parametrize("body,expected", [
    (b'{"associations": [], "popular": []}', None),
    (b'{"error": "No free channels", "code": 110}', (110, "No free channels")),
    (b'{"error": {"code": "200", "message": "low balance"}}', (200, "low balance")),
    (b'{"error": "error 42: bad key"}', (42, "error 42: bad key")),
    ('<yandexsearch><response><error code="15">Искомая комбинация слов нигде не встречается</error></response></yandexsearch>'.encode(), (15, "Искомая комбинация слов нигде не встречается")),
    (b"<yandexsearch><response><results/></response></yandexsearch>", None),
    (b"", (None, "empty body")),
    (b"{broken", (None, "malformed json")),
])
def test_extract_error(body, expected):
    assert xr.extract_error(body) == expected


def test_fetch_success_first_try():
    client, calls, sleeps = make_client([(200, b'{"popular": []}')])
    assert client.fetch(xr.Task("wordstat_words", "x")) == b'{"popular": []}'
    assert len(calls) == 1 and sleeps == []


def test_fetch_retries_on_no_free_channels_then_succeeds():
    client, calls, sleeps = make_client([
        (200, b'{"error": "busy", "code": 110}'),
        (200, b'{"error": "busy", "code": 110}'),
        (200, b'{"popular": []}'),
    ])
    assert client.fetch(xr.Task("wordstat_words", "x")) == b'{"popular": []}'
    assert len(calls) == 3 and sleeps == [1.0, 2.0]


def test_fetch_thread_limit_uses_server_delay():
    client, _, sleeps = make_client([
        (200, b'{"error": "too many threads, wait 12 sec", "code": 115}'),
        (200, b'{"popular": []}'),
    ])
    client.fetch(xr.Task("wordstat_words", "x"))
    assert sleeps == [12.0]


def test_fetch_gives_up_after_max_attempts():
    client, calls, _ = make_client([(200, b'{"error": "busy", "code": 110}')] * 3, max_attempts=3)
    with pytest.raises(xr.XmlRiverError) as exc:
        client.fetch(xr.Task("wordstat_words", "x"))
    assert exc.value.code == 110 and exc.value.retryable and len(calls) == 3


@pytest.mark.parametrize("code", [2, 31, 42, 45, 200, 400])
def test_fatal_errors_are_not_retried(code):
    client, calls, _ = make_client([(200, json.dumps({"error": "e", "code": code}).encode())])
    with pytest.raises(xr.XmlRiverError) as exc:
        client.fetch(xr.Task("wordstat_words", "x"))
    assert exc.value.code == code and not exc.value.retryable and len(calls) == 1


def test_empty_serp_is_a_valid_result():
    body = b'<yandexsearch><response><error code="15">nothing</error></response></yandexsearch>'
    client, _, _ = make_client([(200, body)])
    assert client.fetch(xr.Task("serp", "x")) == body


def test_http_429_waits_ten_minutes():
    client, _, sleeps = make_client([(429, b""), (200, b'{"popular": []}')])
    client.fetch(xr.Task("wordstat_words", "x"))
    assert sleeps == [600]


def test_http_5xx_is_retried():
    client, _, sleeps = make_client([(502, b"bad gateway"), (200, b'{"popular": []}')])
    client.fetch(xr.Task("wordstat_words", "x"))
    assert sleeps == [5]


def test_network_errors_are_retried_then_raised():
    client, calls, _ = make_client([OSError("reset")] * 3)
    with pytest.raises(xr.XmlRiverError) as exc:
        client.fetch(xr.Task("wordstat_words", "x"))
    assert exc.value.retryable and len(calls) == 3


def test_balance_parsing():
    client, calls, _ = make_client([(200, b"421.95")])
    assert client.balance() == 421.95
    assert "/api/get_balance/" in calls[0]
    assert xr.parse_balance(b'{"balance": "12,5"}') == 12.5
    with pytest.raises(ValueError):
        xr.parse_balance(b"no digits")


def test_client_requires_credentials():
    with pytest.raises(ValueError):
        xr.Client("", "k")


def test_raw_html_page_is_success_when_complete():
    assert xr.extract_error(b"<!DOCTYPE html><html><body>ok</body></html>") is None
    assert xr.extract_error(b"<html lang=ru><body>ok</body></HTML>\n") is None


def test_raw_html_page_incomplete_is_retryable():
    code, message = xr.extract_error(b"<!DOCTYPE html><html><body>cut")
    assert code == 500 and code in xr.RETRYABLE_CODES


def test_no_free_channels_111_is_retried():
    """Код 111 («Нет свободных каналов для сбора данных») временный: в serp1 так упали 132 запроса."""
    body = ('<?xml version="1.0"?><yandexsearch><response><error code="111">'
            "Нет свободных каналов для сбора данных. Попробуйте позже.</error></response></yandexsearch>").encode()
    ok = b'<?xml version="1.0"?><yandexsearch><response><results></results></response></yandexsearch>'
    replies = iter([(200, body), (200, ok)])
    sleeps = []
    client = xr.Client("u", "k", fetch=lambda url: next(replies), sleep=sleeps.append)
    assert client.fetch(xr.Task("serp", "ремонт часов")) == ok
    assert len(sleeps) == 1
