# 0003. Write the extracted catalog service in Rust

Date: 2026-12-17. Status: accepted.

## Decision
The catalog read service is Rust (axum, sqlx, rdkafka) with its own Postgres read model and an in-process cache (moka) invalidated by the projector.

## Why
- Read-heavy, latency-sensitive path; small memory footprint (256 MB limit vs 700 MB for each .NET container).
- The contract is fixed by the monolith, so the language is free to change behind it.

## Guardrails
- A contract parity check (scripts/parity.py) compares 100 requests field by field against the monolith before traffic moves. It caught `price` serialized as a string; fixed with exact-number decimal serialization and a unit test.
- The cache key includes a generation counter bumped on every applied change, so a cached response never outlives the data it was built from.
