"""Contract parity: sends the same catalog reads to the monolith and to the new service and compares the
JSON field by field (numbers by value). Run before any traffic moves. Usage: python scripts/parity.py"""

import itertools
import json
import random
import sys
import urllib.request
from decimal import Decimal

MONO, NEW = "http://127.0.0.1:5200", "http://127.0.0.1:8081"


def get(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return r.status, json.loads(r.read(), parse_float=Decimal)
    except urllib.error.HTTPError as e:
        return e.code, None


def diff(a, b, path="$"):
    if type(a) is not type(b) and not (isinstance(a, (int, Decimal)) and isinstance(b, (int, Decimal))):
        return f"{path}: {a!r} vs {b!r}"
    if isinstance(a, dict):
        for k in a.keys() | b.keys():
            if k not in a or k not in b:
                return f"{path}.{k}: missing on {'new' if k in a else 'monolith'}"
            if d := diff(a[k], b[k], f"{path}.{k}"):
                return d
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if d := diff(x, y, f"{path}[{i}]"):
                return d
    elif a != b:
        return f"{path}: {a!r} vs {b!r}"
    return None


random.seed(7)
paths = ["/api/catalog-brands", "/api/catalog-types", "/api/catalog-items/999999999", "/api/catalog-items?pageSize=0&catalogBrandId=99"]
for size, brand, typ in itertools.product([1, 10, 50], [None, 1, 3, 5], [None, 2, 4]):
    q = f"pageSize={size}&pageIndex={random.randint(0, 20000 // size // 6)}"
    q += f"&catalogBrandId={brand}" if brand else ""
    q += f"&catalogTypeId={typ}" if typ else ""
    paths.append(f"/api/catalog-items?{q}")
paths += [f"/api/catalog-items/{i}" for i in random.sample(range(1, 21000), 60)]

fails = 0
for p in paths:
    (sa, a), (sb, b) = get(MONO, p), get(NEW, p)
    d = f"status {sa} vs {sb}" if sa != sb else (diff(a, b) if a is not None else None)
    if d:
        fails += 1
        print(f"MISMATCH {p}: {d}")
print(f"{len(paths) - fails}/{len(paths)} identical")
sys.exit(1 if fails else 0)
