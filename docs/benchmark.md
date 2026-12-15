# Synthetic recovery benchmark

The benchmark runs the production routing, greedy allocation, CP-SAT allocation and independent validator. These workloads are synthetic. The BTS historical replay is covered by the [data provenance](data.md) and [preliminary evaluation](evaluation.md).

## Reproduce

From the repository root with Python 3.12 and uv:

```sh
uv sync --locked
uv run --locked python -m reroute.benchmark --suite --repeat 2 > benchmark-results.json
uv run --locked python -m reroute.benchmark --passengers 500 --flights 200 --seed 43 --scarcity moderate --candidate-limit 25 --time-limit-s 3
```

The CLI writes JSON to stdout. Repeat `--seed` to compare custom seeds. The default suite uses seeds **17, 43 and 101** and the eight configurations below. `--repeat 2` runs each seed twice for **48 paired runs**, all retained in the [raw results](benchmark-results.json). Normal CI runs the small offline benchmark tests without the full suite.

## What the experiment measures

- **Workloads.** Four banks per simulated day connect six spokes to Denver and Chicago, with additional spoke-to-spoke flights and hub links. Roughly 15% of scheduled flights are randomly canceled. Affected bookings are sampled from canceled flights with seed-controlled demand weights. Some include an onward leg with a valid scheduled connection. Scarcity changes only spare seat inventory for a given size and seed. Tight, moderate and loose target 0.6, 1.3 and 3.0 network-wide spare leg seats per affected passenger before per-flight variation and rounding. This ratio includes seats on flights a specific passenger may be unable to use.
- **Fair comparison.** The recovery call generates one set of up to 25 earliest-arriving candidates per passenger and sends it to both strategies. Greedy uses passenger ID order, which follows the seeded booking draw. CP-SAT can improve delay only after protecting recovery count. Its proof applies to retained candidates. The existing validator checks each passenger partition, timing, airport continuity and shared leg capacity.
- **Timing.** Each observation uses a fresh process. The paired end-to-end measurement starts after workload generation and includes one route-generation pass, both allocations, validation and metric construction. It excludes process startup, imports and JSON output. Allocation time includes solver preparation and model construction. The configured CP-SAT budget starts at allocation entry, and the allocator checks the remaining budget before each search phase. Model construction can run past the budget.
- **Memory.** Peak working set is the fresh worker's OS-reported high-water mark, sampled after recovery. It includes interpreter and dependency startup, the workload, Python objects, and resident native CP-SAT memory. This is one process-level peak for the pair. On Linux the CLI uses process peak RSS. [Windows memory counters](https://learn.microsoft.com/en-us/windows/desktop/api/psapi/ns-psapi-process_memory_counters) · [Linux getrusage](https://man7.org/linux/man-pages/man2/getrusage.2.html)
- **Environment.** Windows 11 Home build 26300, Intel Core i9-12900K with 16 physical cores and 24 logical processors, and 63.7 GiB of installed RAM. Python 3.12.13, OR-Tools 9.15.6755, Pydantic 2.14.4, NumPy 2.5.5, pandas 3.1.2 and protobuf 6.33.6. CP-SAT used one search worker. The runs were sequential on one desktop. No CPU affinity or isolation was imposed.

## Recovery and proof

Rows summarize six paired observations each. Rebooked counts are marginal medians by strategy. Improvements are calculated within each paired run, then summarized. The median paired gain can differ from the difference between the displayed medians. The brackets give the full observed range. Recovery percentages, unassigned counts, solver phases, assignment sources, proof bounds and candidate summaries for each repetition are in the JSON.

| Passengers / flights | Scarcity | Budget | Rebooked G / CP | Paired gain | Gain in percentage points | Relative gain | Solver outcomes |
|---|---|---:|---:|---:|---:|---:|---|
| 100 / 50 | Moderate | 3 s | 16 / 17 | 1 [0–2] | 1.0 | 6.25% | 6 proved both objectives |
| 500 / 200 | Moderate | 3 s | 211 / 247 | 19 [16–42] | 3.8 | 7.58% | 6 proved recovery count, delay unproven |
| 1,000 / 500 | Moderate | 3 s | 533 / 533 | 0 [0–0] | 0.0 | 0% | 6 feasible, recovery count unproven |
| 5,000 / 1,000 | Moderate | 3 s | 2,876 / 2,876 | 0 [0–0] | 0.0 | 0% | 6 unknown, all returned greedy |
| 500 / 200 | Tight | 3 s | 116 / 136 | 21 [20–29] | 4.2 | 17.24% | 2 proved both objectives, 4 proved recovery count only |
| 500 / 200 | Loose | 3 s | 377 / 406 | 11 [3–31] | 2.2 | 2.78% | 6 feasible, recovery count unproven |
| 500 / 200 | Moderate | 50 ms | 211 / 211 | 0 [0–0] | 0.0 | 0% | 6 unknown, search never started |
| 500 / 200 | Moderate | 0 s | 211 / 211 | 0 [0–0] | 0.0 | 0% | 6 unknown, greedy returned directly |

All **96 allocations** passed itinerary and capacity validation and accounted for every passenger. All optimized results met or exceeded the greedy lexicographic score. At 1,000 passengers the recovery counts tied, and two runs reduced total delay while preserving the recovered count. In the largest workload, five runs entered search without obtaining an improved incumbent and one exhausted the budget before search. All six returned the greedy result.

### Delay among recovered passengers

The table reports the median of each per-run metric in minutes. Each cell gives **greedy / CP-SAT**. Mean and P95 describe the passengers recovered by that strategy, so they can compare different passenger groups. The median total delay is likewise taken across runs, rather than calculated from the other table entries.

| Passengers / flights | Scarcity | Budget | Mean delay | P95 delay | Total delay |
|---|---|---:|---:|---:|---:|
| 100 / 50 | Moderate | 3 s | 166.5 / 150.0 | 412 / 316 | 3,449 / 2,901 |
| 500 / 200 | Moderate | 3 s | 525.0 / 648.5 | 1,112 / 1,148 | 107,617 / 160,173 |
| 1,000 / 500 | Moderate | 3 s | 522.9 / 522.9 | 1,149 / 1,149 | 285,818 / 285,818 |
| 5,000 / 1,000 | Moderate | 3 s | 542.6 / 542.6 | 1,156 / 1,156 | 1,553,896 / 1,553,896 |
| 500 / 200 | Tight | 3 s | 516.4 / 571.2 | 1,131 / 1,131 | 55,256 / 77,681 |
| 500 / 200 | Loose | 3 s | 433.4 / 693.2 | 983 / 1,179 | 171,210 / 282,805 |
| 500 / 200 | Moderate | 50 ms | 525.0 / 525.0 | 1,112 / 1,112 | 107,617 / 107,617 |
| 500 / 200 | Moderate | 0 s | 525.0 / 525.0 | 1,112 / 1,112 | 107,617 / 107,617 |

At moderate scarcity with 500 passengers, seed 43 recovered 247 versus 205, an increase of 42 passengers or 8.4 percentage points. Across the three seeds the gain ranged from 16 to 42 passengers. Recovery improved at the expense of longer average delays. That trade-off was especially pronounced with loose inventory, where median mean delay rose from 433 to 693 minutes.

## Runtime and scalability

Medians across six observations per row. Peak is the median process high-water mark in MiB. The last column counts retained passenger–itinerary pairs, including multiple passengers competing for the same flights.

| Passengers / flights | Scarcity | Budget | Routing (ms) | Greedy (ms) | CP-SAT allocation (ms) | Paired total (ms) | Peak (MiB) | Candidates |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 100 / 50 | Moderate | 3 s | 0.24 | 0.14 | 23.65 | 24.21 | 90.0 | 169 |
| 500 / 200 | Moderate | 3 s | 3.71 | 5.07 | 3,008 | 3,017 | 124.3 | 8,050 |
| 1,000 / 500 | Moderate | 3 s | 14.10 | 13.26 | 3,028 | 3,058 | 161.5 | 21,661 |
| 5,000 / 1,000 | Moderate | 3 s | 37.70 | 86.76 | 3,025 | 3,164 | 319.2 | 116,588 |
| 500 / 200 | Tight | 3 s | 3.75 | 5.62 | 3,008 | 3,018 | 119.1 | 8,050 |
| 500 / 200 | Loose | 3 s | 3.73 | 4.09 | 3,013 | 3,022 | 121.2 | 8,050 |
| 500 / 200 | Moderate | 50 ms | 3.77 | 4.94 | 139.59 | 149.12 | 92.2 | 8,050 |
| 500 / 200 | Moderate | 0 s | 3.92 | 5.24 | 4.63 | 14.52 | 86.8 | 8,050 |

![Recovery across seat scarcity levels and log-scale allocation runtime by workload size](benchmark-comparison.png)

A separate seed-17 diagnostic timed entry to model construction and entry and exit of the native solve call. At 500 passengers and a 50 ms budget, model and solver setup took **137 ms** and search never ran. At 5,000 passengers and a three-second budget, setup took **1.99 s**, the first search took **0.93 s**, and routing took **38 ms**. These are single diagnostic observations. The paired medians above use the uninstrumented runs. Model setup is a meaningful bottleneck under these budgets, and the measured build and search times explain why more candidates do not necessarily produce a better incumbent within the same budget.

## Limits

These results describe eight synthetic configurations and three seeds on one host. Repetitions measure timing variation for the same seeded workload. The experiment does not estimate airline-wide recovery or show how the solver behaves with longer budgets, different route caps or a different network. The model permits waiting for a later departure and limits itinerary duration from the first replacement leg. This can produce substantial delays in multi-day scenarios. Peak resident memory includes shared mappings and imports and is not a measure of solver-only heap usage. Wall-clock cutoffs can produce different incumbents and proof states on another run.
