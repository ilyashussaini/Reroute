# Deploy the portfolio demo

Reroute uses a single Docker web service. FastAPI serves the built dashboard, the bundled six-scenario catalog and the recovery API. The image runs one Uvicorn process as UID/GID 10001. The process binds to `0.0.0.0:$PORT`, with 8000 as the local default. `GET /healthz` checks HTTP readiness after the bundled catalog loads. The container uses the lockfiles and starts from the small BTS fixture without contacting BTS.

## Render configuration

After approval and merge, authorize Render to read the private repository and create a **Docker Web Service** from `main`. Use [render.yaml](../render.yaml) as the configuration reference, or apply it as a Blueprint once you are ready for Render to create a public service. Choose **Free**, set health check path `/healthz`, set `REROUTE_PUBLIC_DEMO=1`, and leave automatic deploys off. Render supplies `PORT` (normally 10000). Leave the Docker command and service root at their defaults. No persistent disk, separate service, secret value, or historical download is required. Confirm the deployed SHA, open the dashboard, check health, and run a comparison before sharing its URL. For a regression, roll back to the previous healthy deployment or suspend the demo. [Render web services](https://render.com/docs/web-services) · [Blueprint reference](https://render.com/docs/blueprint-spec)

## Demo request limits

| Control | Public demo behavior |
|---|---|
| Allowed workload | Six built-in scenario IDs. The benchmark generator is a local CLI. |
| Recovery options | Up to 25 candidates per passenger and five seconds of solver budget. Higher values within the local API schema receive 422 with an explanation. |
| Request body | Up to 512 bytes of actual body data (including streamed input) and three seconds to receive it. Oversized bodies receive 413 and stalled uploads receive 408. |
| Admission | One in-flight recovery POST per process, including body intake. A simultaneous request receives 503 with `Retry-After: 1`. There is no application recovery queue. |
| Rate | 30 admitted recovery POSTs per rolling minute, shared across visitors. Excess requests receive 429 with `Retry-After`. Requests admitted for body/model validation count toward the limit. Health, reads and static assets use no recovery quota. |

The single-process window uses a monotonic clock and ignores forwarding headers. The Docker command also disables Uvicorn proxy-header processing. Restarts clear the counter. A single visitor can consume the shared quota, and extra processes or replicas each have their own limits. This controls expensive application work on a small demo and provides no per-client allocation of requests or edge-level denial-of-service protection. Keep one worker and one instance. Local Docker and the development API keep their preexisting 250-candidate and 60-second bounds unless demo mode is enabled. The solver budget measures allocator time and does not guarantee an HTTP deadline.

## Constrained smoke check

```sh
docker build -t reroute:milestone-4 .
docker run -d --name reroute-demo-check --memory 512m --memory-swap 512m --cpus 0.1 -e REROUTE_PUBLIC_DEMO=1 -e PORT=10000 -p 127.0.0.1:10000:10000 reroute:milestone-4
uv run --locked python scripts/smoke_demo.py http://127.0.0.1:10000
docker exec reroute-demo-check cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events
docker inspect --format '{{.State.OOMKilled}}' reroute-demo-check
docker stop reroute-demo-check
```

Use a fresh container because the smoke test exercises the global rate limit. To verify quota recovery, wait for the returned `Retry-After` and post `{}` to `/scenarios/hub/recover` again before stopping it.

On Docker Desktop with 512 MiB of memory, swap disabled and 0.1 CPU, the final application run reached health in about **23.4 s** after the smoke process started. The dashboard and both initial JS/CSS assets returned 200. Paired greedy plus CP-SAT recovery across the six scenarios took **3.5–93.6 ms** per request. The eight-way burst yielded one 200 and seven 503 responses. Recovery returned 200 after the burst and after the rate window expired. The container's cgroup high-water mark was **97.5 MiB** with zero OOM events. An earlier run of the same image setup with a larger body cap peaked at **305.4 MiB**. The cgroup measure includes memory charged for file cache as well as process memory.

**Hosting decision.** Render Free is a reasonable starting tier for the bounded, occasional-use demo. It currently costs **$0/month** for **512 MB and 0.1 CPU**, subject to plan allowances including 750 instance hours per workspace per month. Render documents a spin-down after 15 minutes idle and roughly one minute to wake. The local Docker smoke results do not measure Render routing, platform startup, or concurrent visitor experience. If cold starts are unacceptable, the smallest listed always-on option is **Starter at $7/month** for **512 MB and 0.5 CPU**, before any separately billed usage. [Compute plans](https://render.com/docs/compute-plans) · [Free tier limits](https://render.com/docs/free) · [Pricing](https://render.com/pricing)
