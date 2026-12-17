# Legacy modernization: monolith to services, zero downtime

Showcase project. The open-source eShopOnWeb .NET monolith (MIT, `monolith/`) moves to services with the strangler fig pattern **while it serves traffic**:

- A YARP gateway is the single entry point.
- A feature flag (OpenFeature + flagd) moves catalog reads to a new Rust service, request by request.
- SQL Server change data capture, Debezium and Redpanda keep the new service's Postgres in sync.
- The monolith's code is not changed for the extraction.

![Cutover under load](docs/screenshots/02-cutover.png)

## Results

| What | Result |
|---|---|
| Cutover under load: 150 reads/s through shadow, 10%, 50%, 100%, rollback to 0%, back to 100% | **54,001 reads, 0 failed** (two 6-minute runs, same result) |
| Flag change to traffic moved | about 1 to 2 s, no restarts or deploys |
| Contract parity, monolith vs new service, 100 requests field by field | **100/100 identical** (13/100 before the price fix below) |
| Catalog read latency at 150 reads/s, same requests | new service p95 **4.1 ms** vs monolith 7.1 ms |
| At 1,500 reads/s | new service p95 **1.2 ms**, 0 dropped; monolith p95 75 ms, 256 requests dropped |
| CDC freshness: admin price change to visible in the new service | median **1.0 s**, p95 1.1 s, max 1.5 s (was 4.0 s median before tuning) |
| Gateway overhead | +0.27 ms median, +0.29 ms p95 |
| Tests | Rust: 5 (contract, paging, picture URI, LSN ordering, decode), clippy clean; Terraform validates |

Seed data: 20,000 catalog items (the demo ships 12). Numbers are from one Docker host (Docker Desktop, WSL2).

## What testing found

- **Debezium creates a table's topic on its first event.** The projector subscribed to a fixed topic list before the brand and type topics existed, and librdkafka only refreshes every 5 minutes, so it saw items but no brands or types. It now subscribes by pattern with a 10 s refresh.
- **Parity caught a contract bug before any traffic moved.** The new service sent `price` as a JSON string (`"91.76"`) where the monolith sends a number. Fixed with exact-number decimal serialization and a unit test.
- **Shadow mismatches were replication lag, not bugs.** 255 of 9,000 shadow comparisons differed, all on `price` of items being updated during the run.
- **SQL Server's capture job polls every 5 s by default**, which set freshness at 4.0 s median. 1 s polling brought it to 1.0 s.
- **The cache filled the 256 MiB container under load** (253.5 MiB at 1,500 reads/s): a count-capped cache of parsed JSON. It now stores serialized bodies, weighed by bytes and capped at 32 MiB: 15.7 MiB at the same load, p95 1.2 ms.
- **The monolith's list endpoint has a built-in 1 s `Task.Delay`** (a demo artifact upstream). Removed before measuring, so the before/after compares real work.
- **Seeding broke EF Core's HiLo ids**: catalog ids come from a sequence, not identity. The seed inserts above the current block and restarts the sequence past it.
- **Humanizer 3 (pulled in by the flagd provider) ships an analyzer the .NET 8 compiler cannot load.** The gateway drops that one analyzer before compiling.

## How the cutover works

| Step | Flag | Exit check |
|---|---|---|
| Shadow | `catalog-shadow` on | parity mismatches explained (here: only lag on items being edited) |
| Canary | `catalog-read` 10% | 0 errors, latency at or below the monolith |
| Half | 50% | same |
| Full | 100% | same, CDC freshness within target |
| Rollback drill | 0% | traffic back on the monolith within 2 s, 0 errors |

- Writes, the store UI and the Blazor admin stay on the monolith.
- `X-User-Id` makes the split sticky per user; `X-Route-To` is an operator override.
- The read model is idempotent: each row keeps the LSN of the last change applied, so replays, redeliveries and snapshot overlap all converge.

## Architecture

![Containers](docs/diagrams/2-containers.png)

| | |
|---|---|
| ![Context](docs/diagrams/1-context.png) | ![Deployment](docs/diagrams/3-deployment.png) |
| ![Data flow](docs/diagrams/4-data-flow.png) | ![Sequence](docs/diagrams/5-sequence.png) |
| ![Use cases](docs/diagrams/6-use-cases.png) | ![Modules](docs/diagrams/7-modules.png) |
| ![Data model](docs/diagrams/8-data-model.png) | ![State machines](docs/diagrams/9-state-machines.png) |

![Store through the gateway](docs/screenshots/01-store-through-gateway.png)

Decisions in `docs/adr/`: strangler fig behind a flag-routed gateway, CDC instead of dual writes, Rust for the extracted service.

## Run it

```bash
cp .env.example .env
docker compose up -d --build          # SQL Server 2022, monolith (web + API), gateway, flagd, Redpanda, Debezium, Postgres, catalog
bash scripts/setup.sh                 # seed 20,000 items, enable CDC, register the connector
python scripts/parity.py              # contract parity, monolith vs new service
bash scripts/cutover.sh &             # flag steps (edits flags/flags.json; flagd reloads it)
docker run --rm --network legacy-modernization_default -v "$PWD/load:/load" --env-file .env \
  -e GATEWAY=http://gateway:8080 -e MONOLITH=http://publicapi:8080 -e CATALOG=http://catalog:8080 \
  grafana/k6 run /load/cutover.js
```

- Store: http://localhost:8000 (through the gateway).
- Metrics: `/gw/metrics` on the gateway (requests by target, shadow results), `/metrics` on the catalog (CDC applied, change age, cache hits).

## Azure target

`infra/azure` (Terraform, validates):

- Container Apps for the gateway, catalog, monolith, flagd and Debezium.
- Azure SQL Database S3: the lowest DTU tier with CDC.
- PostgreSQL Flexible Server.
- Event Hubs Standard: Kafka API, so Debezium and the consumer stay unchanged.

About **USD 520/month** at the minimum replica counts. Not applied (needs a subscription).

## Limits

- Only catalog reads are extracted. Basket and ordering are next, with the same gateway and CDC path, plus an outbox for writes that move.
- One Docker host: no network partitions or broker failover tested.
- CI is committed but has not run (GitHub Actions billing).
