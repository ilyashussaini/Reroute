from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from reroute.models import Flight, Passenger, Scenario
from reroute.routing import generate
from reroute.validate import validate


BASE = datetime(2022, 12, 1, 12, tzinfo=UTC)


def flight(fid, origin, destination, depart, arrive, **kwargs):
    return Flight(
        id=fid, origin=origin, destination=destination, airline="XX",
        departure=BASE + timedelta(minutes=depart), arrival=BASE + timedelta(minutes=arrive),
        seats=kwargs.pop("seats", 1), **kwargs,
    )


def scenario(flights, **kwargs):
    passenger = Passenger(id="p", origin="A", destination="D", earliest_departure=BASE,
                          original_arrival=BASE + timedelta(hours=1))
    return Scenario(id="test", description="test", provenance="synthetic",
                    flights=flights, passengers=[passenger], **kwargs)


def test_candidates_use_time_windows_and_rank_then_limit():
    s = scenario([
        flight("direct", "A", "D", 5, 220),
        flight("ab", "A", "B", 0, 30),
        flight("bd", "B", "D", 60, 215),
        flight("bc", "B", "C", 60, 90),
        flight("cd", "C", "D", 120, 150),
        flight("tight", "B", "D", 59, 90),
        flight("early", "A", "D", -1, 20),
        flight("slow", "A", "D", 0, 221),
        flight("full", "A", "D", 0, 20, seats=0),
        flight("cxl", "A", "D", 0, 20, canceled=True),
        flight("div", "A", "D", 0, 20, diverted=True),
        flight("late", "A", "D", 5000, 5220),
    ], max_duration_minutes=220)
    routes = [("ab", "bc", "cd"), ("ab", "bd"), ("direct",), ("late",)]
    assert generate(s, 10) == {"p": routes}
    assert generate(s, 2) == {"p": routes[:2]}
    assert validate(s, {"p": routes[0]}, [])["bc"] == 0


def test_tie_breaks_are_order_independent():
    s = scenario([flight("z", "A", "D", 1, 60), flight("a", "A", "D", 2, 60)])
    assert generate(s, 1) == {"p": [("a",)]}


@pytest.mark.parametrize("legs", [
    (), ("missing",), ("wrong-origin",), ("ab",), ("ab", "wrong-origin"),
    ("ab", "tight"), ("cxl",), ("full",), ("div",), ("early",), ("slow",),
    ("ab", "bc", "ce", "ed"),
])
def test_validator_rejects_tampered_assignments(legs):
    s = scenario([
        flight("ab", "A", "B", 0, 15), flight("wrong-origin", "C", "D", 50, 55),
        flight("tight", "B", "D", 44, 60), flight("cxl", "A", "D", 0, 10, canceled=True),
        flight("div", "A", "D", 0, 10, diverted=True), flight("full", "A", "D", 0, 10, seats=0),
        flight("early", "A", "D", -5, 5), flight("slow", "A", "D", 0, 1441),
        flight("bc", "B", "C", 45, 60), flight("ce", "C", "E", 90, 100),
        flight("ed", "E", "D", 130, 140),
    ])
    with pytest.raises(ValueError):
        validate(s, {"p": legs}, [])


def test_shared_capacity_partition_and_empty_scenario():
    s = scenario([flight("ab", "A", "B", 0, 30), flight("bd", "B", "D", 60, 90)])
    q = s.passengers[0].model_copy(update={"id": "q", "origin": "B"})
    s = s.model_copy(update={"passengers": [*s.passengers, q]})
    with pytest.raises(ValueError):
        validate(s, {"p": ("ab", "bd"), "q": ("bd",)}, [])
    for skipped in ([], ["q", "q"], ["p", "q"], ["q", "unknown"]):
        with pytest.raises(ValueError):
            validate(s, {"p": ("ab", "bd")}, skipped)
    assert validate(s, {"p": ("ab", "bd")}, ["q"]) == {"ab": 0, "bd": 0}
    assert generate(s.model_copy(update={"passengers": []}), 1) == {}
    assert generate(scenario([]), 1) == {"p": []}


def test_reject_invalid_inputs():
    f = flight("id", "A", "D", 0, 60)
    with pytest.raises(ValidationError):
        Flight(**(f.model_dump() | {"departure": BASE.replace(tzinfo=None)}))
    with pytest.raises(ValidationError):
        scenario([f, f])
    with pytest.raises(ValidationError):
        flight("id", "A", "D", 0, 0)
    with pytest.raises(ValueError):
        generate(scenario([]), 0)
