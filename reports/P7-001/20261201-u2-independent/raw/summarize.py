import json
import statistics
from pathlib import Path

root = Path(__file__).parent
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8-sig"))
modes = ("baseline", "candidate")
output = {}
for point in ("p1", "p2"):
    values = {mode: [] for mode in modes}
    for run in range(manifest["rounds"]):
        for mode in modes:
            path = root / f"{point}-{mode}-{run}.ns"
            current = [int(x) for x in path.read_text().splitlines()]
            assert len(current) == manifest["timed"] and min(current) > 0
            values[mode].extend(current)
    output[point] = {
        mode: {"p50_ns": statistics.median(data),
               "p95_ns": sorted(data)[(95 * len(data) - 1) // 100],
               "count": len(data)}
        for mode, data in values.items()
    }
    output[point]["p50_reduction_pct"] = (
        100 * (1 - output[point]["candidate"]["p50_ns"] / output[point]["baseline"]["p50_ns"])
    )
print(json.dumps(output, indent=2))
