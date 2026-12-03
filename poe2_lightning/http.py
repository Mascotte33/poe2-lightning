"""Shared HTTP client: one User-Agent, per-host rate limiting, backoff on 429/5xx.

trade2 rate limits come from the `X-Rate-Limit-*` headers; we use at most half of each rule's budget (D-003).
"""
import json
import logging
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from urllib.parse import urlsplit

from poe2_lightning.config import USER_AGENT

log = logging.getLogger("poe2_lightning.http")

# Documented anonymous trade2 IP limits (hits, period_s); replaced by live headers on the first response.
SEED_RULES = {"www.pathofexile.com": [(5, 10), (15, 60), (30, 300), (600, 21600)]}
MIN_INTERVAL_S = 1.0  # politeness floor for every host
RETRIES = 3


class SourceError(Exception):
    def __init__(self, msg, status=None, retry_at=None):
        super().__init__(msg)
        self.status, self.retry_at = status, retry_at  # retry_at: time.time() epoch seconds


def urllib_transport(req, timeout=30):
    """-> (status, headers, body). Tests replace this with recorded responses."""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


def parse_rules(headers):
    """X-Rate-Limit-Rules: Ip -> {'Ip': ([(hits, period, penalty)], [(hits, period, active_penalty)])}"""
    h = {k.lower(): v for k, v in headers.items()}
    out = {}
    for name in filter(None, (s.strip() for s in h.get("x-rate-limit-rules", "").split(","))):
        triples = lambda v: [tuple(int(x) for x in part.split(":")) for part in v.split(",") if part]
        out[name] = (triples(h.get(f"x-rate-limit-{name.lower()}", "")),
                     triples(h.get(f"x-rate-limit-{name.lower()}-state", "")))
    return out


class Client:
    def __init__(self, transport=urllib_transport, sleep=time.sleep, clock=time.time):
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self.rules = {host: list(r) for host, r in SEED_RULES.items()}
        self.hits = defaultdict(deque)          # host -> request times
        self.blocked_until = defaultdict(float)  # host -> epoch s

    def _wait(self, host):
        now = self.clock()
        rules = self.rules.get(host, SEED_RULES.get(host.split("/")[0], []))
        wait = self.blocked_until[host] - now
        hits = self.hits[host]
        if hits:
            wait = max(wait, hits[-1] + MIN_INTERVAL_S - now)
        for max_hits, period in rules:
            recent = [t for t in hits if t > now - period]
            if len(recent) >= max(1, max_hits // 2):
                wait = max(wait, recent[-max(1, max_hits // 2)] + period - now)
        if wait > 0:
            self.sleep(wait)
        self.hits[host].append(self.clock())
        while len(hits) > 1000:
            hits.popleft()

    def _learn(self, host, headers):
        rules = parse_rules(headers)
        if not rules:
            return
        self.rules[host] = [(hits, period) for limits, _ in rules.values() for hits, period, _ in limits]
        for limits, state in rules.values():
            for (max_hits, period, _), (cur, _, penalty) in zip(limits, state):
                until = self.clock() + (penalty or (period if cur >= max(1, max_hits // 2) else 0))
                self.blocked_until[host] = max(self.blocked_until[host], until)

    def get_bytes(self, url, body=None):
        """GET, or POST a JSON body. trade2 search and fetch have separate limit policies, so each gets its own bucket."""
        u = urlsplit(url)
        host = u.hostname + ("/" + u.path.split("/")[3] if u.path.startswith("/api/trade2/") else "")
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if body is not None:
            body, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        req = urllib.request.Request(url, data=body, headers=headers)
        for attempt in range(RETRIES + 1):
            self._wait(host)
            try:
                status, headers, body = self.transport(req)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                status, headers, body = None, {}, str(e).encode()
            self._learn(host, headers)
            if status == 200:
                return body
            if status is not None and status != 429 and status < 500:
                raise SourceError(f"HTTP {status} for {url}", status)
            retry_after = {k.lower(): v for k, v in headers.items()}.get("retry-after")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else 2 ** attempt
            if status == 429:
                self.blocked_until[host] = max(self.blocked_until[host], self.clock() + delay)
            log.warning("%s -> %s, attempt %d/%d, retry in %.0fs", url, status, attempt + 1, RETRIES + 1, delay)
            if attempt < RETRIES:
                self.sleep(delay)
        raise SourceError(f"HTTP {status} for {url} after {RETRIES + 1} attempts", status,
                          self.blocked_until[host] if status == 429 else None)

    def get_json(self, url, body=None):
        try:
            return json.loads(self.get_bytes(url, body))
        except ValueError as e:
            raise SourceError(f"malformed JSON from {url}: {e}") from e
