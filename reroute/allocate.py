"""Allocate independently rebookable passengers across shared flight seats."""

from collections import defaultdict
from datetime import timedelta
from math import isfinite
from time import perf_counter

from ortools.sat.python import cp_model

_MICROSECOND = timedelta(microseconds=1)


def allocate(scenario, candidates, strategy, time_limit_s=10.0):
    """Return assigned passenger IDs and proof information for the retained routes."""
    if strategy not in {"greedy", "optimized"}:
        raise ValueError("unknown recovery strategy")
    if not isfinite(time_limit_s) or time_limit_s < 0:
        raise ValueError("time_limit_s must be finite and nonnegative")

    started = perf_counter()
    flights = {f.id: f for f in scenario.flights}
    passengers = sorted(scenario.passengers, key=lambda p: p.id)
    remaining = {f.id: f.seats for f in flights.values()}
    assigned = {}
    costs = {}
    for passenger in passengers:
        for route in candidates[passenger.id]:
            delay = flights[route[-1]].arrival - passenger.original_arrival
            # Schedules have minute precision. Microseconds also preserve sub-minute inputs.
            costs[passenger.id, route] = max(0, delay // _MICROSECOND)
            if passenger.id not in assigned and all(remaining[leg] > 0 for leg in route):
                assigned[passenger.id] = route
                for leg in route:
                    remaining[leg] -= 1

    info = {
        "status": "GREEDY",
        "assignment_source": "greedy",
        "optimal": False,
        "phases": [],
        "recovery_upper_bound": None,
        "delay_lower_bound_minutes": None,
    }
    if strategy == "optimized":
        # The independently feasible greedy incumbent survives a timeout in either phase.
        info.update(status="UNKNOWN", recovery_upper_bound=sum(bool(candidates[p.id]) for p in passengers))
        if not costs:
            info.update(status="OPTIMAL", optimal=True, delay_lower_bound_minutes=0)
        elif perf_counter() - started < time_limit_s:
            assigned = _optimize(flights, passengers, candidates, costs, assigned, info, started + time_limit_s)

    info.update(
        recovered=len(assigned),
        total_delay_minutes=sum(costs[item] for item in assigned.items()) / 60_000_000,
        runtime_s=perf_counter() - started,
    )
    return assigned, info


def _optimize(flights, passengers, candidates, costs, assigned, info, deadline):
    def score(solution):
        return len(solution), -sum(costs[item] for item in solution.items())

    model = cp_model.CpModel()
    choices = {}
    by_leg = defaultdict(list)
    for passenger in passengers:
        by_passenger = []
        for route in candidates[passenger.id]:
            var = model.new_bool_var("")
            choices[passenger.id, route] = var
            model.add_hint(var, int(assigned.get(passenger.id) == route))
            by_passenger.append(var)
            for leg in route:
                by_leg[leg].append(var)
        model.add_at_most_one(by_passenger)
    for leg, variables in by_leg.items():
        model.add(sum(variables) <= flights[leg].seats)

    recovered = sum(choices.values())
    model.maximize(recovered)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1

    for phase in ("recover_passengers", "minimize_delay"):
        budget = deadline - perf_counter()
        if budget <= 0:
            info["status"] = "UNKNOWN"
            break
        solver.parameters.max_time_in_seconds = budget
        status = solver.solve(model)
        name = solver.status_name(status)
        info["status"] = name
        bound = objective = None
        if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            solution = {p: r for (p, r), var in choices.items() if solver.value(var)}
            if score(solution) >= score(assigned):
                assigned = solution
                info["assignment_source"] = "cp_sat"
            objective = solver.objective_value
            bound = solver.best_objective_bound
            if phase == "recover_passengers":
                info["recovery_upper_bound"] = int(bound)
            else:
                objective /= 60_000_000
                bound /= 60_000_000
                info["delay_lower_bound_minutes"] = bound
        elif status != cp_model.UNKNOWN:
            raise RuntimeError(f"Unexpected CP-SAT status {name} for feasible allocation")
        info["phases"].append({
            "objective": phase, "status": name, "value": objective, "best_bound": bound,
        })
        if status != cp_model.OPTIMAL:
            break
        if phase == "recover_passengers":
            model.add(recovered == len(assigned))
            model.minimize(sum(costs[key] * var for key, var in choices.items()))
            model.clear_hints()
            for (p, r), var in choices.items():
                model.add_hint(var, int(assigned.get(p) == r))
        else:
            info["optimal"] = True
    return assigned
