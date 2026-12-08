from collections.abc import Mapping, Sequence
from datetime import timedelta

from .models import Scenario


def validate(
    scenario: Scenario, assignments: Mapping[str, Sequence[str]], unassigned: Sequence[str],
) -> dict[str, int]:
    """Check the passenger partition and replay each leg against the original scenario."""
    passengers = {p.id: p for p in scenario.passengers}
    skipped = set(unassigned)
    if len(skipped) != len(unassigned) or skipped.intersection(assignments):
        raise ValueError("passenger appears multiple times")
    if skipped.union(assignments) != set(passengers):
        raise ValueError("assignment and unassigned IDs must cover exactly the affected passengers")
    flights = {f.id: f for f in scenario.flights}
    remaining = {f.id: f.seats for f in scenario.flights}
    connection = timedelta(minutes=scenario.min_connection_minutes)
    duration = timedelta(minutes=scenario.max_duration_minutes)
    for pid, path in assignments.items():
        if not 1 <= len(path) <= 3 or any(fid not in flights for fid in path):
            raise ValueError(f"invalid itinerary for {pid}")
        p = passengers[pid]
        airport, ready = p.origin, p.earliest_departure
        visited = {airport}
        for fid in path:
            f = flights[fid]
            if f.origin != airport or f.destination in visited or f.departure < ready:
                raise ValueError(f"invalid connection or departure on {fid} for {pid}")
            if f.canceled or f.diverted or remaining[fid] < 1:
                raise ValueError(f"unavailable flight or insufficient seats on {fid}")
            remaining[fid] -= 1
            airport, ready = f.destination, f.arrival + connection
            visited.add(airport)
        if airport != p.destination or flights[path[-1]].arrival - flights[path[0]].departure > duration:
            raise ValueError(f"invalid destination or travel duration for {pid}")
    return remaining
