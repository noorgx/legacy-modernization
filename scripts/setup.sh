#!/usr/bin/env bash
# One-time lab setup after `docker compose up -d`: seed the catalog, turn on CDC, register the Debezium connector.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
mkdir -p cdc/secrets && printf 'password=%s\n' "$MSSQL_SA_PASSWORD" > cdc/secrets/mssql.properties
sql() { MSYS_NO_PATHCONV=1 docker compose exec -T sqlserver /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P "$MSSQL_SA_PASSWORD" -b "$@"; }
until sql -Q "SELECT COUNT(*) FROM [Microsoft.eShopOnWeb.CatalogDb].dbo.CatalogBrands" >/dev/null 2>&1; do sleep 3; done
sql -i /dev/stdin < scripts/seed-catalog.sql
sql -i /dev/stdin < cdc/enable-cdc.sql
until curl -sf localhost:8083/connectors >/dev/null; do sleep 3; done
curl -s -X PUT -H 'Content-Type: application/json' localhost:8083/connectors/eshop-catalog/config \
  --data "$(python -c 'import json,sys; print(json.dumps(json.load(open("cdc/register-connector.json"))["config"]))')" >/dev/null
echo "connector: $(curl -s localhost:8083/connectors/eshop-catalog/status | python -c 'import sys,json; d=json.load(sys.stdin); print(d["connector"]["state"], [t["state"] for t in d["tasks"]])')"
