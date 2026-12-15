"""Exercise a fresh, running REROUTE_PUBLIC_DEMO container over HTTP."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from threading import Barrier
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and "src" in attrs:
            self.paths.append(attrs["src"])
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.paths.append(attrs["href"])


def main(base: str):
    def request(path, body=None, headers=None):
        start = perf_counter()
        req = Request(base + path, body, {"Content-Type": "application/json", **(headers or {})})
        try:
            response = urlopen(req, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read(), perf_counter() - start

    deadline = perf_counter() + 30
    started = perf_counter()
    while True:
        try:
            status, body, _ = request("/healthz")
            if status == 200 and json.loads(body) == {"status": "ok"}:
                break
        except (URLError, ConnectionError):
            pass
        if perf_counter() >= deadline:
            raise RuntimeError("Demo failed to become healthy")
        sleep(0.1)
    ready_s = perf_counter() - started
    status, html, _ = request("/")
    assert status == 200 and b"Reroute" in html
    assets = Assets()
    assets.feed(html.decode())
    assert assets.paths and all(request(asset)[0] == 200 for asset in assets.paths)
    status, body, _ = request("/scenarios")
    scenarios = json.loads(body)
    assert status == 200 and len(scenarios) == 6

    times = {}
    for scenario in scenarios:
        scenario_id = scenario["id"]
        status, body, elapsed = request(f"/scenarios/{scenario_id}/recover", b'{"strategy":"both"}')
        assert status == 200, (scenario_id, status, body)
        assert json.loads(body)["results"].keys() == {"greedy", "optimized"}
        times[scenario_id] = round(elapsed * 1000, 1)

    route = "/scenarios/hub/recover"
    assert request(route, b" " * 512 + b"{}")[0] == 413
    assert request(route, b'{"time_limit_s":6}')[0] == 422
    gate = Barrier(8)

    def compete(_):
        gate.wait(timeout=5)
        return request(route, b"{}")[0]

    with ThreadPoolExecutor(max_workers=8) as pool:
        concurrent = list(pool.map(compete, range(8)))
    assert 200 in concurrent and 503 in concurrent and set(concurrent) <= {200, 503}, concurrent
    assert request(route, b"{}")[0] == 200

    for i in range(31):
        status, _, _ = request(route, b'{"strategy":"greedy"}', {"X-Forwarded-For": f"203.0.113.{i}"})
        if status == 429:
            break
        assert status == 200, status
    else:
        raise AssertionError("Expected a global rate limit")
    assert request("/healthz")[0] == 200
    print(json.dumps(dict(ready_s=ready_s, paired_recovery_ms=times, concurrent_statuses=concurrent,
                          rate_limit=status, dashboard_assets=len(assets.paths)), indent=2))


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
