import pytest
from fastapi.testclient import TestClient

from reroute.api import app

client = TestClient(app)


def test_every_scenario_has_a_valid_comparison():
    scenarios = client.get("/scenarios").json()
    assert len(scenarios) == 6
    for summary in scenarios:
        path = "/scenarios/" + summary["id"]
        scenario = client.get(path).json()
        response = client.post(path + "/recover", json={})
        assert response.status_code == 200, response.text
        comparison = response.json()
        assert "synthetic" in comparison["provenance"].lower()
        results = comparison["results"]
        assert set(results) == {"greedy", "optimized"}
        for result in results.values():
            metrics = result["metrics"]
            assert metrics["affected"] == len(scenario["passengers"])
            assert metrics["recovered"] + len(result["unassigned"]) == metrics["affected"]
            assert metrics["capacity_violations"] == 0
        assert results["optimized"]["metrics"]["recovered"] >= results["greedy"]["metrics"]["recovered"]


def test_greedy_trap_and_pruning():
    path = "/scenarios/greedy-trap/recover"
    results = client.post(path, json={}).json()["results"]
    assert results["greedy"]["metrics"]["recovered"] == 1
    assert results["optimized"]["metrics"]["recovered"] == 2
    pruned = client.post(path, json={"candidate_limit": 1, "strategy": "optimized"}).json()
    assert list(pruned["results"]) == ["optimized"]
    assert pruned["results"]["optimized"]["metrics"]["recovered"] == 1


@pytest.mark.parametrize("body", [{"strategy": "unknown"}, {"candidate_limit": 0},
                                   {"time_limit_s": -1}, {"seats": 5}])
def test_bad_options(body):
    assert client.post("/scenarios/abundant/recover", json=body).status_code == 422


def test_unknown_scenario():
    assert client.get("/scenarios/missing").status_code == 404
    assert client.post("/scenarios/missing/recover", json={}).status_code == 404
