"""Run comparable allocations against a single immutable candidate set."""

from math import ceil
from time import perf_counter

from .allocate import allocate
from .routing import generate
from .validate import validate


def run(scenario, strategies=("greedy", "optimized"), candidate_limit=25, time_limit_s=5.0):
    start = perf_counter()
    candidates = generate(scenario, candidate_limit)
    route_seconds = perf_counter() - start
    flights = {f.id: f for f in scenario.flights}
    results = {}
    for strategy in strategies:
        assignments, solver = allocate(scenario, candidates, strategy, time_limit_s)
        unassigned = [p.id for p in scenario.passengers if p.id not in assignments]
        remaining = validate(scenario, assignments, unassigned)
        delays = sorted(
            max(0, (flights[assignments[p.id][-1]].arrival - p.original_arrival).total_seconds() / 60)
            for p in scenario.passengers if p.id in assignments
        )
        n = len(delays)
        affected = len(scenario.passengers)
        results[strategy] = dict(
            assignments=assignments, unassigned=unassigned, remaining_capacity=remaining, solver=solver,
            metrics=dict(affected=affected, recovered=n, unassigned=len(unassigned),
                         recovery_percent=100 * n / affected if affected else None,
                         mean_delay_minutes=sum(delays) / n if n else None,
                         p95_delay_minutes=delays[ceil(0.95 * n) - 1] if n else None,
                         total_delay_minutes=sum(delays), capacity_violations=0),
        )
    return dict(scenario_id=scenario.id, provenance=scenario.provenance,
                candidate_limit=candidate_limit, candidate_counts={p: len(v) for p, v in candidates.items()},
                route_generation_s=route_seconds, results=results)
