from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import product
from types import SimpleNamespace

import pytest

from reroute.allocate import allocate


def scenario(capacities=(1, 1, 1), demand=2):
    start = datetime(2022, 12, 1, tzinfo=UTC)
    flights = [
        SimpleNamespace(id=name, seats=seats, arrival=start + timedelta(minutes=minutes))
        for (name, minutes), seats in zip([("in", 30), ("out", 90), ("direct", 200)], capacities, strict=True)
    ]
    passengers = [
        SimpleNamespace(id=name, original_arrival=start + timedelta(minutes=100))
        for name in reversed(["A", "B"][:demand])
    ]
    return SimpleNamespace(flights=flights, passengers=passengers)


ROUTES = {"A": [("in", "out"), ("direct",)], "B": [("out",)]}


def test_shared_seat_greedy_trap():
    s = scenario()
    greedy, info = allocate(s, ROUTES, "greedy", 1)
    assert greedy == {"A": ("in", "out")}
    assert info["total_delay_minutes"] == 0
    solution, info = allocate(s, ROUTES, "optimized", 5)
    assert solution == {"A": ("direct",), "B": ("out",)}
    assert (info["status"], info["optimal"]) == ("OPTIMAL", True)
    assert info["total_delay_minutes"] == info["delay_lower_bound_minutes"] == 100
    assert info["recovery_upper_bound"] == 2


@pytest.mark.parametrize("capacities", list(product(range(2), range(3), range(2))))
def test_matches_exhaustive_allocation(capacities):
    s = scenario(capacities)
    best = (0, 0)
    available = {f.id: f.seats for f in s.flights}
    arrivals = {f.id: f.arrival for f in s.flights}
    for routes in product(*[[None, *ROUTES[p.id]] for p in s.passengers]):
        used = Counter(leg for r in routes if r for leg in r)
        if any(n > available[leg] for leg, n in used.items()):
            continue
        delay = sum(max(0, (arrivals[r[-1]] - p.original_arrival).total_seconds() / 60)
                    for p, r in zip(s.passengers, routes, strict=True) if r)
        best = max(best, (sum(r is not None for r in routes), -delay))
    assignments, info = allocate(s, ROUTES, "optimized", 5)
    assert (len(assignments), -info["total_delay_minutes"]) == best
    assert info["optimal"]


@pytest.mark.parametrize("limit", [0, 1e-12])
def test_time_limit_keeps_feasible_baseline_without_claiming_proof(limit):
    assignments, info = allocate(scenario(), ROUTES, "optimized", limit)
    assert assignments == {"A": ("in", "out")}
    assert info["status"] == "UNKNOWN" and not info["optimal"]
    assert info["recovery_upper_bound"] == 2
    assert info["delay_lower_bound_minutes"] is None


@pytest.mark.parametrize("strategy", ["greedy", "optimized"])
def test_no_passengers(strategy):
    assignments, info = allocate(scenario(demand=0), {}, strategy)
    assert assignments == {}
    assert info["recovered"] == info["total_delay_minutes"] == 0


def test_unreachable_passengers():
    solution, info = allocate(scenario(), {"A": [], "B": []}, "optimized")
    assert not solution
    assert info["optimal"] and info["recovery_upper_bound"] == 0


def test_second_phase_unknown_preserves_primary_solution(monkeypatch):
    from ortools.sat.python import cp_model

    solve = cp_model.CpSolver.solve
    calls = 0

    def stop_second_phase(self, model):
        nonlocal calls
        calls += 1
        return solve(self, model) if calls == 1 else cp_model.UNKNOWN

    monkeypatch.setattr(cp_model.CpSolver, "solve", stop_second_phase)
    solution, info = allocate(scenario(), ROUTES, "optimized", 5)
    assert len(solution) == info["recovery_upper_bound"] == 2
    assert info["status"] == "UNKNOWN" and not info["optimal"]
    assert [phase["status"] for phase in info["phases"]] == ["OPTIMAL", "UNKNOWN"]
    assert info["delay_lower_bound_minutes"] is None
