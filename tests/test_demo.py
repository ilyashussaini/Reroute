from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from reroute.api import create_app
from reroute.demo import BODY_LIMIT, REQUESTS_PER_MINUTE

RECOVER = "/scenarios/hub/recover"


def test_demo_health_and_bundled_catalog():
    with TestClient(create_app(public_demo=True)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert len(client.get("/scenarios").json()) == 6
        assert client.post("/scenarios/synthetic-100-50-17-moderate/recover", json={}).status_code == 404


@pytest.mark.parametrize("body", [{"candidate_limit": 26}, {"time_limit_s": 5.1}])
def test_demo_options_are_bounded_but_local_options_are_preserved(monkeypatch, body):
    engine = Mock(return_value={})
    monkeypatch.setattr("reroute.api.run", engine)
    with TestClient(create_app(public_demo=True)) as client:
        response = client.post(RECOVER, json=body)
        assert response.status_code == 422
        assert response.json()["detail"].startswith("Public demo limits")
        engine.assert_not_called()
    with TestClient(create_app()) as client:
        assert client.post(RECOVER, json=body).status_code == 200
        engine.assert_called_once()


def test_demo_rejects_large_body_before_optimization(monkeypatch):
    engine = Mock(return_value={})
    monkeypatch.setattr("reroute.api.run", engine)
    headers = {"Content-Type": "application/json"}
    with TestClient(create_app(public_demo=True)) as client:
        assert client.post(RECOVER, content=b" " * BODY_LIMIT + b"{}", headers=headers).status_code == 413
        assert client.post(RECOVER, content=iter([b" " * BODY_LIMIT, b"{}"]), headers=headers).status_code == 413
        engine.assert_not_called()
        assert client.post(RECOVER, content=b" " * (BODY_LIMIT - 2) + b"{}", headers=headers).status_code == 200


def test_demo_refuses_concurrent_work_without_queuing(monkeypatch):
    started, release = Event(), Event()

    def run(*_args):
        started.set()
        assert release.wait(5)
        return {}

    monkeypatch.setattr("reroute.api.run", run)
    with TestClient(create_app(public_demo=True)) as client, ThreadPoolExecutor() as pool:
        first = pool.submit(client.post, RECOVER, json={})
        try:
            assert started.wait(5)
            assert client.get("/healthz").status_code == 200
            refused = client.post(RECOVER, json={})
            assert refused.status_code == 503 and refused.headers["Retry-After"] == "1"
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
        assert client.post(RECOVER, json={}).status_code == 200


def test_global_limit_ignores_forwarded_addresses_and_expires(monkeypatch):
    timestamp = [100.0]
    monkeypatch.setattr("reroute.demo.monotonic", lambda: timestamp[0])
    engine = Mock(return_value={})
    monkeypatch.setattr("reroute.api.run", engine)
    with TestClient(create_app(public_demo=True)) as client:
        for i in range(REQUESTS_PER_MINUTE):
            assert client.post(RECOVER, json={}, headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code == 200
        response = client.post(RECOVER, json={}, headers={"Forwarded": "for=192.0.2.1"})
        assert response.status_code == 429 and response.headers["Retry-After"] == "60"
        assert engine.call_count == REQUESTS_PER_MINUTE
        assert client.get("/scenarios").status_code == 200
        timestamp[0] += 60
        assert client.post(RECOVER, json={}).status_code == 200
