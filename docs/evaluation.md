# Preliminary evaluation

Run `uv run python -m reroute.evaluate` to evaluate every scenario on the same inputs as the API. Each scenario generates one set of routes for both strategies. The JSON includes passenger assignments, unused seats, per-passenger candidate counts and each solver phase's status, incumbent value and bound.

The table below records a single local run with the default 25 candidates per passenger and five-second optimization budget. Times are wall-clock measurements and vary by machine. Recovery uses all affected passengers as its denominator. Mean and nearest-rank p95 delay use recovered passengers only. An empty delay sample has no mean or percentile.


| Scenario | Strategy | Affected | Rebooked | Unassigned | Recovery % | Mean delay (min) | p95 (min) | Total delay (min) | Seat violations | Routing (ms) | Allocation (ms) | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| abundant | greedy | 3 | 3 | 0 | 100.0 | 133.3 | 170 | 400 | 0 | 0.036 | 0.015 | GREEDY |
| abundant | optimized | 3 | 3 | 0 | 100.0 | 133.3 | 170 | 400 | 0 | 0.036 | 4.157 | OPTIMAL |
| competition | greedy | 4 | 1 | 3 | 25.0 | 60.0 | 60 | 60 | 0 | 0.031 | 0.014 | GREEDY |
| competition | optimized | 4 | 1 | 3 | 25.0 | 55.0 | 55 | 55 | 0 | 0.031 | 0.986 | OPTIMAL |
| hub | greedy | 5 | 3 | 2 | 60.0 | 133.3 | 170 | 400 | 0 | 0.032 | 0.014 | GREEDY |
| hub | optimized | 5 | 4 | 1 | 80.0 | 152.5 | 170 | 610 | 0 | 0.032 | 1.301 | OPTIMAL |
| unreachable | greedy | 2 | 0 | 2 | 0.0 | — | — | 0 | 0 | 0.016 | 0.003 | GREEDY |
| unreachable | optimized | 2 | 0 | 2 | 0.0 | — | — | 0 | 0 | 0.016 | 0.003 | OPTIMAL |
| greedy-trap | greedy | 2 | 1 | 1 | 50.0 | 60.0 | 60 | 60 | 0 | 0.016 | 0.007 | GREEDY |
| greedy-trap | optimized | 2 | 2 | 0 | 100.0 | 135.0 | 170 | 270 | 0 | 0.016 | 0.925 | OPTIMAL |
| bts-replay | greedy | 5 | 5 | 0 | 100.0 | 160.4 | 226 | 802 | 0 | 0.065 | 0.035 | GREEDY |
| bts-replay | optimized | 5 | 5 | 0 | 100.0 | 160.4 | 226 | 802 | 0 | 0.065 | 7.930 | OPTIMAL |

The Chicago passenger in the greedy trap takes the only leg that connects to New York. Routing that passenger onto the later Chicago departure recovers both people. The longer average delay reflects the additional recovery and the later Chicago arrival. In the historical replay, each strategy recovers all five simulated passengers with the same total delay.

The fixture covers all 20 DEN-to-LAS departures on December 23, with two synthetic spare seats on every available flight. Five simulated passengers originally held seats on WN3268. All other examples use synthetic schedules as well as synthetic bookings and seats. These small scenarios establish behavior. They do not estimate recovery gains across airlines.
