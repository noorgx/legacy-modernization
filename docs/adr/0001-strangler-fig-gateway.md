# 0001. Strangler fig behind a YARP gateway, routed by feature flag

Date: 2026-12-17. Status: accepted.

## Context
eShopOnWeb is a working .NET monolith (MVC store, Blazor admin, public API, one SQL Server). The catalog is read far more than it is written, so it is extracted first.

## Decision
- One public entry point: a YARP gateway (.NET 8) in front of the monolith. Clients never call a backend directly.
- Catalog reads (`GET /api/catalog-items`, `/api/catalog-brands`, `/api/catalog-types`) match one route. An OpenFeature flag served by flagd (`catalog-read`, fractional split) chooses the monolith or the new service per request. `X-User-Id` makes the split sticky per user; `X-Route-To` is the operator override.
- Writes, the store UI and the admin stay on the monolith.
- A second flag (`catalog-shadow`) mirrors reads to the new service and compares JSON in the background before any real traffic moves.

## Options compared
| | Gateway + flag (chosen) | DNS / load balancer weights | Change callers |
|---|---|---|---|
| Per-request split, sticky users | yes | no (per connection) | no |
| Rollback | edit one flag, seconds | DNS TTL, minutes | redeploy callers |
| Shadow compare | yes | no | no |

## Consequences
- The gateway is on every request: measured cost in the README.
- flagd reloads the flag file without restarts; in production the file comes from Git (GitOps) or the flagd operator.
