# Reroute
Reroute finds replacement itineraries after flight cancellations and allocates limited seats across passengers. In the two-passenger example, the first passenger can take either Chicago departure. Giving them the later one saves the only New York connection for the second passenger. Greedy recovers one passenger and global optimization recovers both.

**[Try the live demo](https://reroute-t0qq.onrender.com/)**

The demo runs on Render Free. After 15 minutes of inactivity, the service may sleep. If the first visit takes about a minute to load, allow it time to start. [Render Free hosting limitations](https://render.com/docs/free#spinning-down-on-idle)

[Desktop comparison](docs/dashboard-desktop.png) · [Mobile workspace](docs/dashboard-mobile.png)

![Denver hub recovery comparison and flight inspector](docs/dashboard-desktop.png)

## Scalability benchmark

Milestone 3 measures the existing recovery engine on 48 paired runs across seeded synthetic networks. At 500 passengers and 200 flights with moderate seat scarcity and a three-second budget, CP-SAT recovered **16–42 more passengers** across the three seeds, a gain of **3.2–8.4 percentage points**. At 5,000 passengers and 1,000 flights, both strategies recovered a median of **2,876 passengers**. The largest runs returned the greedy fallback, with a median paired runtime of **3.16 seconds** and peak working set of **319 MiB**. The validator accepted all 96 allocations.

```sh
uv run --locked python -m reroute.benchmark --suite --repeat 2 > benchmark-results.json
```

[Benchmark report and methodology](docs/benchmark.md) · [All raw results](docs/benchmark-results.json)

## Run the dashboard

```sh
docker build -t reroute .
docker run --rm -p 127.0.0.1:8000:8000 reroute
```

Open [Reroute on localhost](http://127.0.0.1:8000/). Choose a scenario and run **Compare both**, then use **View recovery results** to jump to the comparison. Select a strategy in the table to switch the displayed allocation. Select a passenger to highlight all legs in their recovery itinerary. The flight inspector shows individual flights, remaining synthetic seats and the passengers sharing each leg. Selecting an airport or route filters its flight menu.

## Architecture

React, TypeScript, Vite and Tailwind provide the dashboard. FastAPI serves the production bundle and recovery API from one container. Python indexes scheduled legs as a time-dependent graph, generates one candidate set for both strategies, and compares greedy allocation with OR-Tools CP-SAT. An independent validator checks assignments against the original schedules and capacities. DuckDB stores the historical import for local analysis, while deployed startup reads the bundled replay fixture.

[Render deployment and measured resource use](docs/deployment.md) · [Publication and licensing audit](docs/publication-audit.md)

### Develop and test

Use Python 3.12, uv and Node 24. From the repository root:

```sh
uv sync --locked
npm ci --prefix web
npm run build --prefix web
uv run pytest -q
npm exec --prefix web -- playwright install chromium
npm test --prefix web
```

Playwright starts FastAPI and exercises the built dashboard at desktop and mobile sizes. Its normal recovery tests use the actual engine. Response interception covers controlled server errors, delayed responses, and zero-demand and infeasible outputs that the bundled scenarios cannot produce. To regenerate the screenshots, set `REROUTE_SCREENSHOTS=1` and run the browser suite.

For hot reload, run `uv run uvicorn reroute.api:app` and `npm run dev --prefix web` in separate terminals and open [the Vite development server](http://127.0.0.1:5173/). Vite forwards scenario requests to FastAPI. The production build serves the same dashboard and API from one origin.

The map uses D3's Albers projection, U.S. Census Bureau state boundaries, and fixed airport coordinates for DEN, LAS, OMA, ORD and JFK. The basemap and fonts ship locally. Curves connect scheduled endpoints, and parallel flights are grouped by airport pair and status. The flight inspector exposes each underlying leg. Times use UTC. The historical replay represents a retrospective availability snapshot with synthetic passengers, seat counts and inter-carrier rules. [State boundaries from us-atlas](https://github.com/topojson/us-atlas) · [Pinned OpenFlights airport coordinates](https://github.com/jpatokal/openflights/blob/2e38b7b630b1ad1341e36357ede6eb8b8247d544/data/airports.dat) · [License notices](web/public/licenses)

## Run the backend directly

From the repository root, use Python 3.12 and uv. The lockfile pins runtime and test dependencies. Tests and demos use a bundled BTS extract.

```sh
uv sync --locked
uv run pytest -q
uv run python -m reroute.evaluate
uv run uvicorn reroute.api:app
```

Open the [interactive API documentation](http://127.0.0.1:8000/docs).

| Method | Path | Response |
|---|---|---|
| GET | `/scenarios` | Available cases and provenance |
| GET | `/scenarios/{id}` | Scheduled flights, synthetic seats, original passenger itineraries and timing constraints |
| POST | `/scenarios/{id}/recover` | Assigned passenger-to-leg IDs, explicitly unassigned IDs, remaining seats, metrics and solver proofs |

For example, post `{"strategy":"both","candidate_limit":25,"time_limit_s":5}` to `/scenarios/greedy-trap/recover` in the API docs. An empty object uses those defaults. The other strategy values are `greedy` and `optimized`. Both strategies share a single route-generation pass. GitHub Actions runs the fixture-based suite on Linux, builds the image and loads the bundled scenarios inside it.

## Historical data and replay

Run `uv run python -m reroute.ingest` to verify and import the official December 2022 BTS Reporting Carrier On-Time Performance ZIP into `data/flights.duckdb`. The month contained 557,095 flights and 30,582 cancellations. The three-airport subset contains 3,371 flights, including 225 canceled and two diverted. The raw archive and local database stay under the ignored data directory. The API reads an offline projection produced by the same importer. [Source, SHA-256, time zones and reproducible extraction](docs/data.md)

The historical replay uses all 20 Denver-to-Las Vegas departures on December 23. WN3268 was canceled. Five simulated passengers seek new seats starting at its scheduled departure. Every available departure has two synthetic spare seats. The replay assumes all recorded cancellations and diversions are known at the decision point. Routing uses only scheduled times. The database retains recorded delays for retrospective analysis.

## Routing and allocation

1. **Build the graph.** Each flight is a directed edge with UTC departure and arrival times. The routing engine indexes available legs by origin and by airport pair. It binary-searches the first eligible departure, explores up to three legs and rejects repeated airports. Each connection requires at least 30 minutes by default. Maximum trip duration defaults to 24 hours from first replacement departure through final arrival, including layovers. A passenger may wait before that first departure.
2. **Retain candidate itineraries.** Keep each passenger's earliest K arrivals, breaking ties by leg count and flight IDs. Positive leg duration allows the search to stop scanning departures once they cannot beat the Kth arrival. Equivalent passengers share route searches. K limits the alternatives available to both allocators. With K=1, the later Chicago flight drops out and even the optimizer can recover only one passenger in the two-passenger example.
3. **Allocate seats.** Greedy processes passenger IDs in ascending order and reserves one seat on every leg of the earliest feasible itinerary. CP-SAT uses a Boolean variable per passenger and itinerary, at most one itinerary per passenger and one shared capacity constraint per flight. First it maximizes recovery. Once it proves that count optimal, it fixes the count and minimizes the sum of positive arrival delays relative to original scheduled arrivals. Early arrivals contribute zero.
4. **Report proof and feasibility.** The two solver phases share one time budget. A timeout preserves the best feasible assignment seen, including the greedy starting solution. The response includes each attempted phase, objective value and available bound. Overall optimality applies to the retained candidates. The validator independently replays each assignment against the original flights, checks that every passenger is accounted for exactly once, and recomputes remaining capacity.

The HTTP layer delegates to `reroute.recovery.run`. The evaluation CLI calls the same function directly. All durations in the metrics are minutes unless the field ends in `_s` (seconds).

## Results and scope

Both strategies recovered all five simulated passengers in the historical replay, with 802 total minutes of arrival delay. In the synthetic hub disruption, CP-SAT recovered four of five people versus three for greedy. Mean delay increased from 133.3 to 152.5 minutes while recovering the extra passenger. The evaluation includes ties, unreachable passengers and runtime for each strategy. [All six scenario comparisons](docs/evaluation.md)

All passenger demand, original bookings, seat availability and booking policies are synthetic. Each passenger can travel independently, so parties can split. Any carrier may accept any passenger. A uniform connection threshold represents transfer time. Commercial agreements, terminal-specific transfers, real-time disruption notices and live seat inventory are outside this model. The six small cases demonstrate correctness and trade-offs. The scalability benchmark uses separate seeded synthetic workloads.
