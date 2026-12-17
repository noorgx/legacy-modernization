"""Draws the cutover run: requests per second served by each backend, with flag steps and failures.
Usage: uv run --with matplotlib python scripts/cutover_chart.py results/cutover-run2.csv.gz docs/screenshots/02-cutover.png"""

import csv
import gzip
import sys
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
served, failed = {"monolith": Counter(), "catalog": Counter()}, Counter()
t0 = None
with gzip.open(src, "rt") as f:
    for row in csv.DictReader(f):
        t = int(row["timestamp"])
        tags = dict(kv.split("=", 1) for kv in row["extra_tags"].split("&") if "=" in kv)  # k6 puts custom tags here
        t0 = t if t0 is None else min(t0, t)
        if row["metric_name"] == "served" and tags.get("target") in served:
            served[tags["target"]][t] += 1
        elif row["metric_name"] == "http_req_failed" and tags.get("kind") == "read" and float(row["metric_value"]) == 1:
            failed[t] += 1

end = max(max(c) for c in served.values() if c)
xs = list(range(0, end - t0 + 1))
mono = [served["monolith"][t0 + x] for x in xs]
new = [served["catalog"][t0 + x] for x in xs]

fig, ax = plt.subplots(figsize=(12, 4.6), dpi=150)
ax.stackplot(xs, new, mono, colors=["#0072B2", "#E69F00"], labels=["Rust catalog service", "Monolith"], edgecolor="white", linewidth=0.3)
for x, label in [(0, "shadow"), (60, "10%"), (120, "50%"), (180, "100%"), (240, "rollback 0%"), (285, "100%")]:
    ax.axvline(x, color="#495057", linewidth=0.8, linestyle=(0, (3, 3)))
    ax.text(x + 2, max(m + n for m, n in zip(mono, new)) * 1.02, label, fontsize=9, color="#212529")
ax.set_xlim(0, xs[-1])
ax.set_ylim(0, max(m + n for m, n in zip(mono, new)) * 1.12)
ax.set_xlabel("seconds into the run")
ax.set_ylabel("reads served per second")
total_failed = sum(failed.values())
ax.set_title(f"Catalog reads during cutover: {sum(mono) + sum(new):,} reads, {total_failed} failed", loc="left", fontsize=12)
ax.legend(loc="lower right", bbox_to_anchor=(1, 1.0), frameon=False, ncol=2)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.grid(axis="y", color="#E9ECEF")
fig.tight_layout()
fig.savefig(out)
print(out, sum(mono), sum(new), total_failed)
