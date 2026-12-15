import json
import subprocess
import sys
from datetime import timedelta

import pytest

from reroute.benchmark import measure
from reroute.workloads import generate_workload


def test_workload_is_reproducible_and_scarcity_only_changes_inventory():
    moderate = generate_workload(100, 50, 17, "moderate")
    assert moderate == generate_workload(100, 50, 17, "moderate")
    assert moderate != generate_workload(100, 50, 43, "moderate")
    tight = generate_workload(100, 50, 17, "tight")
    loose = generate_workload(100, 50, 17, "loose")
    assert moderate.passengers == tight.passengers == loose.passengers
    assert [f.model_dump(exclude={"seats"}) for f in moderate.flights] == [
        f.model_dump(exclude={"seats"}) for f in tight.flights
    ]
    assert sum(f.seats for f in tight.flights) < sum(f.seats for f in loose.flights)
    assert "synthetic" in moderate.provenance


@pytest.mark.parametrize("seed", [17, 43, 101])
def test_disrupted_original_bookings_have_valid_itineraries(seed):
    scenario = generate_workload(100, 50, seed, "moderate")
    flights = {flight.id: flight for flight in scenario.flights}
    assert len(flights) == 50 and len(scenario.passengers) == 100
    assert all(flight.departure < flight.arrival for flight in flights.values())
    assert any(flight.canceled for flight in flights.values())
    assert all(flight.seats == 0 for flight in flights.values() if flight.canceled)
    assert any(len(p.original_flight_ids) == 2 for p in scenario.passengers)
    for passenger in scenario.passengers:
        first, *onward = [flights[fid] for fid in passenger.original_flight_ids]
        assert first.canceled and first.origin == passenger.origin
        assert passenger.earliest_departure == first.departure
        if onward:
            assert first.destination == onward[0].origin
            assert onward[0].departure - first.arrival >= timedelta(minutes=scenario.min_connection_minutes)
        last = onward[-1] if onward else first
        assert (last.destination, last.arrival) == (passenger.destination, passenger.original_arrival)


def test_measured_recovery_reports_validated_assignments_and_comparable_objectives():
    row = measure(100, 50, 17, "moderate", 25, 3)
    assert row["peak_process_bytes"] > 0
    assert row["end_to_end_s"] >= row["route_generation_s"] > 0
    assert 0 < row["candidates"]["total"] <= row["passengers"] * row["candidate_limit"]
    greedy, optimized = (row["results"][strategy] for strategy in ("greedy", "optimized"))
    for result in (greedy, optimized):
        metrics = result["metrics"]
        assert result["validated"] and metrics["capacity_violations"] == 0
        assert metrics["affected"] == metrics["recovered"] + metrics["unassigned"] == 100
        assert result["direct_assignments"] + result["connecting_assignments"] == metrics["recovered"]
        assert result["solver"]["recovered"] == metrics["recovered"]
        assert result["solver"]["total_delay_minutes"] == metrics["total_delay_minutes"]
    assert greedy["direct_assignments"] and greedy["connecting_assignments"]
    gain = optimized["metrics"]["recovered"] - greedy["metrics"]["recovered"]
    assert gain >= 0
    if not gain:
        assert optimized["metrics"]["total_delay_minutes"] <= greedy["metrics"]["total_delay_minutes"]
    assert row["improvement"]["passengers"] == gain
    assert row["improvement"]["percentage_points"] == gain


def test_cli_fresh_process_reports_zero_budget_fallback():
    completed = subprocess.run(
        [sys.executable, "-m", "reroute.benchmark", "--passengers", "100", "--flights", "50",
         "--seed", "43", "--candidate-limit", "8", "--time-limit-s", "0"],
        check=True, capture_output=True, text=True,
    )
    report = json.loads(completed.stdout)
    row, = report["runs"]
    assert (row["seed"], row["candidate_limit"], row["repetition"]) == (43, 8, 1)
    assert report["environment"]["solver_workers"] == 1
    assert row["candidates"]["total"] > 0 and row["peak_process_bytes"] > 0
    greedy, optimized = (row["results"][strategy] for strategy in ("greedy", "optimized"))
    assert greedy["metrics"] == optimized["metrics"]
    assert optimized["solver"]["status"] == "UNKNOWN"
    assert optimized["solver"]["assignment_source"] == "greedy"
    assert not optimized["solver"]["optimal"] and optimized["solver"]["phases"] == []
