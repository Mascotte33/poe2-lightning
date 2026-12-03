import pytest

from poe2_lightning.config import USER_AGENT
from poe2_lightning.http import Client, SourceError, parse_rules

URL = "https://www.pathofexile.com/api/trade2/data/leagues"
# Recorded trade2 rate-limit headers (format: hits:period:penalty).
TRADE_HEADERS = {"X-Rate-Limit-Policy": "trade-search-request-limit", "X-Rate-Limit-Rules": "Ip",
                 "X-Rate-Limit-Ip": "5:10:60,15:60:300,30:300:1800",
                 "X-Rate-Limit-Ip-State": "1:10:0,1:60:0,1:300:0"}


class Fake:
    """Replays (status, headers, body) responses; fake clock advanced by sleep."""

    def __init__(self, *responses):
        self.responses, self.requests, self.t, self.slept = list(responses), [], 1000.0, []

    def transport(self, req, timeout=30):
        self.requests.append((self.t, req))
        return self.responses.pop(0)

    def sleep(self, s):
        self.slept.append(s)
        self.t += s

    def client(self):
        return Client(self.transport, self.sleep, lambda: self.t)


def test_user_agent_and_json():
    f = Fake((200, {}, b'{"result": []}'))
    assert f.client().get_json(URL) == {"result": []}
    assert f.requests[0][1].get_header("User-agent") == USER_AGENT


def test_429_honours_retry_after_then_succeeds():
    f = Fake((429, {"Retry-After": "30"}, b""), (200, {}, b"{}"))
    assert f.client().get_json(URL) == {}
    assert f.requests[1][0] - f.requests[0][0] >= 30


def test_5xx_retries_then_source_error():
    f = Fake(*[(503, {}, b"down")] * 4)
    with pytest.raises(SourceError) as e:
        f.client().get_bytes(URL)
    assert e.value.status == 503 and len(f.requests) == 4


def test_429_exhausted_reports_retry_at():
    f = Fake(*[(429, {"Retry-After": "60"}, b"")] * 4)
    with pytest.raises(SourceError) as e:
        f.client().get_bytes(URL)
    assert e.value.status == 429 and e.value.retry_at >= f.t


def test_404_is_not_retried():
    f = Fake((404, {}, b'{"next_change_id":1,"markets":[]}'))
    with pytest.raises(SourceError) as e:
        f.client().get_bytes(URL)
    assert e.value.status == 404 and len(f.requests) == 1


def test_malformed_json_is_source_error():
    with pytest.raises(SourceError, match="malformed"):
        Fake((200, {}, b"<html>")).client().get_json(URL)


def test_network_error_is_retried():
    calls = []

    def transport(req, timeout=30):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("connection reset")
        return 200, {}, b"{}"
    assert Client(transport, lambda s: None).get_json(URL) == {}


def test_parse_rules():
    assert parse_rules(TRADE_HEADERS) == {"Ip": ([(5, 10, 60), (15, 60, 300), (30, 300, 1800)],
                                                 [(1, 10, 0), (1, 60, 0), (1, 300, 0)])}


def test_uses_at_most_half_the_budget():
    f = Fake(*[(200, TRADE_HEADERS, b"{}")] * 6)
    c = f.client()
    for _ in range(6):
        c.get_bytes(URL)
    times = [t for t, _ in f.requests]
    # 5 hits per 10 s allowed -> we use 2: never 3 requests inside any 10 s window
    assert all(times[i + 2] - times[i] >= 10 for i in range(len(times) - 2))


def test_penalty_blocks_host():
    headers = dict(TRADE_HEADERS, **{"X-Rate-Limit-Ip-State": "6:10:60,6:60:0,6:300:0"})
    f = Fake((200, headers, b"{}"), (200, {}, b"{}"))
    c = f.client()
    c.get_bytes(URL)
    c.get_bytes(URL)
    assert f.requests[1][0] - f.requests[0][0] >= 60


def test_hosts_are_limited_independently():
    f = Fake((200, {}, b"{}"), (200, {}, b"{}"))
    c = f.client()
    c.get_bytes(URL)
    c.get_bytes("https://poe.ninja/x")
    assert f.slept == []


def test_post_json_and_separate_search_fetch_buckets():
    blocked = dict(TRADE_HEADERS, **{"X-Rate-Limit-Ip-State": "3:10:0,1:60:0,1:300:0"})  # search at half budget
    f = Fake((200, blocked, b'{"id": "q"}'), (200, {}, b"{}"))
    c = f.client()
    assert c.get_json("https://www.pathofexile.com/api/trade2/search/poe2/X", {"query": {}}) == {"id": "q"}
    req = f.requests[0][1]
    assert req.get_method() == "POST" and req.data == b'{"query": {}}'
    assert req.get_header("Content-type") == "application/json"
    c.get_json("https://www.pathofexile.com/api/trade2/fetch/a?query=q")  # fetch is not held by the search block
    assert f.slept == [] and f.requests[1][1].get_method() == "GET"
