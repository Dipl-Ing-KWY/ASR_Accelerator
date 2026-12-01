import json
from pathlib import Path
import sys

ledger = json.loads(Path(sys.argv[1]).read_bytes())
rows = ledger["works"]
assert len(rows) == 48
old_scan = new_scan = 0
extra_requested = 0
for point in ("p1","p2"):
    fixed = [row for row in rows if row["node"] == point]
    fill = {row["tx_bytes"] for row in fixed if row["mode"] == "FILL"}
    hit = {row["tx_bytes"] for row in fixed if row["mode"] == "HIT"}
    assert len(fixed) == 24 and len(fill) == len(hit) == 1
    assert sum(row["mode"] == "FILL" for row in fixed) == 2
    old_scan += 24*(next(iter(fill))+72)
    new_scan += sum(row["tx_bytes"]+72 for row in fixed)
    extra_requested += next(iter(hit))+72
assert old_scan - new_scan == 1081344
print(json.dumps({"tx_baseline_scanned_bytes": old_scan,
                  "tx_candidate_scanned_bytes": new_scan,
                  "extra_coherent_requested_bytes": extra_requested,
                  "prefix_bytes_each_work": 8, "trailer_bytes_each_work": 64},indent=2))
