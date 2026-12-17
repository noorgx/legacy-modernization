# 0002. Feed the new service with CDC (Debezium), not dual writes

Date: 2026-12-17. Status: accepted.

## Context
The new catalog service needs its own data store, filled from the monolith's SQL Server, while the monolith keeps writing.

## Options
- **Dual writes in the monolith:** change every write path; a crash between the two writes leaves them out of sync.
- **Shared database:** the new service reads the monolith's tables; no independence, schema changes break both.
- **CDC (chosen):** SQL Server change data capture reads the transaction log; Debezium publishes each committed row change to Kafka (Redpanda); the service projects it into Postgres.

## Decision
CDC. The monolith is not changed at all (one SQL script turns on CDC for three tables).

## Consequences
- Reads on the new service are eventually consistent: measured freshness in the README.
- The projector must be idempotent: at-least-once delivery, snapshot overlapping the stream, replays. Each row stores the change position (commit LSN | change LSN) and an upsert lands only when newer. Deletes are tombstones, so an old insert replayed later cannot bring a row back.
- No foreign keys in the read model: brand, type and item changes come on separate topics with no order between them.
- Topic subscription is by pattern: Debezium creates a table's topic on its first event, and a fixed list subscribed earlier missed the brand and type topics (found in testing).
