from bisect import bisect_left, insort
from collections import defaultdict
from datetime import datetime, timedelta
from functools import cache
from operator import attrgetter

from .models import Flight, Scenario


def generate(scenario: Scenario, candidate_limit: int) -> dict[str, list[tuple[str, ...]]]:
    """Return the earliest K simple itineraries of at most three legs per passenger."""
    if candidate_limit < 1:
        raise ValueError("candidate_limit must be positive")
    outgoing: dict[tuple[str, str | None], list[Flight]] = defaultdict(list)
    for f in sorted(scenario.flights, key=attrgetter("departure", "id")):
        if f.seats and not f.canceled and not f.diverted:
            outgoing[f.origin, None].append(f)
            outgoing[f.origin, f.destination].append(f)
    connection = timedelta(minutes=scenario.min_connection_minutes)
    duration = timedelta(minutes=scenario.max_duration_minutes)

    @cache
    def routes(origin: str, destination: str, earliest: datetime):
        best: list[tuple[datetime, int, tuple[str, ...]]] = []

        def visit(airport, ready, deadline, legs, visited):
            # At the last hop, only flights directly to the destination can qualify.
            flights = outgoing[airport, destination if len(legs) == 2 else None]
            start = bisect_left(flights, ready, key=attrgetter("departure"))
            for i in range(start, len(flights)):
                f = flights[i]
                if deadline is not None and f.departure >= deadline:
                    break
                if len(best) == candidate_limit and f.departure >= best[-1][0]:
                    break
                if f.destination in visited:
                    continue
                latest = deadline if deadline is not None else f.departure + duration
                if f.arrival > latest:
                    continue
                path = (*legs, f.id)
                if f.destination == destination:
                    insort(best, (f.arrival, len(path), path))
                    if len(best) > candidate_limit:
                        best.pop()
                elif len(path) < 3:
                    visit(f.destination, f.arrival + connection, latest, path, visited | {f.destination})

        visit(origin, earliest, None, (), {origin})
        return [path for _, _, path in best]

    return {
        p.id: routes(p.origin, p.destination, p.earliest_departure).copy()
        for p in scenario.passengers
    }
