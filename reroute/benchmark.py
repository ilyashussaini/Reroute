"""Measure paired recovery runs on synthetic workloads in fresh processes."""

import argparse
import ctypes
import importlib.metadata
import json
import math
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from time import perf_counter

from .recovery import run
from .workloads import SEATS_PER_PASSENGER, generate_workload

SEEDS = (17, 43, 101)
MATRIX = (
    (100, 50, "moderate", 3.0),
    (500, 200, "moderate", 3.0),
    (1000, 500, "moderate", 3.0),
    (5000, 1000, "moderate", 3.0),
    (500, 200, "tight", 3.0),
    (500, 200, "loose", 3.0),
    (500, 200, "moderate", 0.05),
    (500, 200, "moderate", 0.0),
)


def peak_resident_bytes() -> int:
    if sys.platform == "win32":
        from ctypes import wintypes

        class MemoryCounters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                             "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                             "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD,
        ]
        kernel.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = MemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.PeakWorkingSetSize

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def environment() -> dict:
    cpu = platform.processor()
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return dict(
        os=platform.platform(), architecture=platform.machine(), cpu=cpu or platform.machine(),
        logical_cpus=os.cpu_count(), python=platform.python_version(),
        dependencies={package: importlib.metadata.version(package)
                      for package in ("ortools", "pydantic", "numpy", "pandas", "protobuf")},
        solver_workers=1,
        peak_memory_method=(
            "Windows K32GetProcessMemoryInfo PeakWorkingSetSize" if sys.platform == "win32"
            else "getrusage(RUSAGE_SELF).ru_maxrss converted to bytes"
        ),
    )


def measure(passengers: int, flights: int, seed: int, scarcity: str,
            candidate_limit: int, time_limit_s: float) -> dict:
    scenario = generate_workload(passengers, flights, seed, scarcity)
    start = perf_counter()
    report = run(scenario, candidate_limit=candidate_limit, time_limit_s=time_limit_s)
    elapsed = perf_counter() - start
    peak_bytes = peak_resident_bytes()

    results = {}
    for name, result in report["results"].items():
        metrics = result["metrics"]
        if metrics["affected"] != passengers or metrics["recovered"] + metrics["unassigned"] != passengers:
            raise RuntimeError("recovery did not account for all passengers")
        if metrics["capacity_violations"]:
            raise RuntimeError("recovery exceeded flight capacity")
        results[name] = dict(
            metrics=metrics, solver=result["solver"],
            direct_assignments=sum(len(legs) == 1 for legs in result["assignments"].values()),
            connecting_assignments=sum(len(legs) > 1 for legs in result["assignments"].values()),
            validated=True,  # run() already replays each assignment and raises on failure.
        )

    greedy = results["greedy"]["metrics"]
    optimized = results["optimized"]["metrics"]
    gain = optimized["recovered"] - greedy["recovered"]
    if (optimized["recovered"], -optimized["total_delay_minutes"]) < (
        greedy["recovered"], -greedy["total_delay_minutes"],
    ):
        raise RuntimeError("optimized result was worse than its greedy starting solution")
    counts = list(report["candidate_counts"].values())
    airports = {f.origin for f in scenario.flights} | {f.destination for f in scenario.flights}
    return dict(
        scenario_id=scenario.id, provenance=scenario.provenance, seed=seed, scarcity=scarcity,
        passengers=passengers, flights=flights, airports=len(airports),
        canceled_flights=sum(f.canceled for f in scenario.flights),
        original_connecting_bookings=sum(len(p.original_flight_ids) > 1 for p in scenario.passengers),
        recovery_seats=sum(f.seats for f in scenario.flights),
        candidate_limit=candidate_limit, time_limit_s=time_limit_s,
        candidates=dict(total=sum(counts), mean=sum(counts) / passengers,
                        max=max(counts), zero=counts.count(0), at_limit=counts.count(candidate_limit)),
        route_generation_s=report["route_generation_s"], end_to_end_s=elapsed,
        peak_process_bytes=peak_bytes, results=results,
        improvement=dict(passengers=gain, percentage_points=100 * gain / passengers,
                         relative_percent=100 * gain / greedy["recovered"] if greedy["recovered"] else None),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passengers", type=int, default=100)
    parser.add_argument("--flights", type=int, default=50)
    parser.add_argument("--seed", type=int, action="append", help="repeat for multiple seeds")
    parser.add_argument("--scarcity", choices=SEATS_PER_PASSENGER, default="moderate")
    parser.add_argument("--candidate-limit", type=int, default=25)
    parser.add_argument("--time-limit-s", type=float, default=3.0)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--suite", action="store_true", help="run the documented experiment matrix")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.passengers < 1 or args.flights < 32 or args.candidate_limit < 1 or args.repeat < 1:
        parser.error("use positive counts and at least 32 flights")
    if not math.isfinite(args.time_limit_s) or args.time_limit_s < 0:
        parser.error("time budget must be finite and nonnegative")
    seeds = args.seed or (SEEDS if args.suite else SEEDS[:1])
    if args.worker:
        print(json.dumps(measure(args.passengers, args.flights, seeds[0], args.scarcity,
                                 args.candidate_limit, args.time_limit_s), allow_nan=False))
        return

    started_at = datetime.now(UTC).isoformat()
    matrix = MATRIX if args.suite else [(args.passengers, args.flights, args.scarcity, args.time_limit_s)]
    runs = []
    for passengers, flights, scarcity, budget in matrix:
        for seed in seeds:
            for repetition in range(1, args.repeat + 1):
                command = [
                    sys.executable, "-m", "reroute.benchmark", "--worker",
                    "--passengers", str(passengers), "--flights", str(flights),
                    "--seed", str(seed), "--scarcity", scarcity, "--time-limit-s", str(budget),
                    "--candidate-limit", str(args.candidate_limit),
                ]
                result = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True)
                runs.append(dict(repetition=repetition, **json.loads(result.stdout)))
    print(json.dumps(dict(started_at_utc=started_at, environment=environment(), runs=runs),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
