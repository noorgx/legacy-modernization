"""End-to-end CDC check: change a price in the monolith's SQL Server and time how long until the new Rust
catalog service returns it (SQL Server CDC -> Debezium -> Redpanda -> projector -> Postgres -> API).

Run: python scripts/cdc_check.py [rounds]   (after scripts/setup.sh)
"""

import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request

CATALOG = "http://127.0.0.1:8081"
ITEM = 1000
PASSWORD = next(line.split("=", 1)[1].strip() for line in open(".env") if line.startswith("MSSQL_SA_PASSWORD="))


def sql(q: str) -> None:
    subprocess.run(
        ["docker", "compose", "exec", "-T", "sqlserver", "/opt/mssql-tools18/bin/sqlcmd", "-C", "-S", "localhost",
         "-U", "sa", "-P", PASSWORD, "-b", "-d", "Microsoft.eShopOnWeb.CatalogDb", "-Q", q],
        check=True, capture_output=True, env={**os.environ, "MSYS_NO_PATHCONV": "1"},
    )


def price() -> float:
    with urllib.request.urlopen(f"{CATALOG}/api/catalog-items/{ITEM}", timeout=5) as r:
        return float(json.load(r)["catalogItem"]["price"])


def main() -> None:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    seen = []
    for n in range(rounds):
        target = round(price() + 1.0, 2)
        t0 = time.perf_counter()
        sql(f"UPDATE dbo.Catalog SET Price = {target} WHERE Id = {ITEM}")
        while price() != target:
            if time.perf_counter() - t0 > 30:
                raise SystemExit(f"round {n + 1}: price {target} not visible after 30 s")
            time.sleep(0.05)
        ms = (time.perf_counter() - t0) * 1000
        seen.append(ms)
        print(f"round {n + 1}: item {ITEM} price -> {target:.2f}, visible in the catalog service after {ms:.0f} ms")
    print(f"median {statistics.median(seen):.0f} ms, max {max(seen):.0f} ms over {rounds} changes")


if __name__ == "__main__":
    main()
