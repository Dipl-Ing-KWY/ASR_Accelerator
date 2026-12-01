import json
from pathlib import Path

root = Path(__file__).parent
ledger = json.loads((root / "ledger.json").read_text(encoding="utf-8"))
totals = dict(a_bytes=0, b_bytes=0, parameter_bytes=0, tx_bytes=0,
              rx_bytes=0, k_vectors=0, lane_macs=0)
for i, row in enumerate(ledger["works"]):
    k = (2432, 640)[i // 24]
    tile = i % 24
    fill = tile % 12 == 0
    assert (row["m0"], row["n0"], row["k"], row["mode"]) == (
        (tile // 12) * 16, (tile % 12) * 16, k, "FILL" if fill else "HIT")
    payload = 8 + 16 * k * (1 + fill)
    assert (row["tx_offset"], row["rx_offset"], row["tx_bytes"], row["rx_bytes"]) == (
        totals["tx_bytes"], totals["rx_bytes"], payload, 1024)
    totals["a_bytes"] += 16 * k * fill
    totals["b_bytes"] += 16 * k
    totals["parameter_bytes"] += 8
    totals["tx_bytes"] += payload
    totals["rx_bytes"] += 1024
    totals["k_vectors"] += k
    totals["lane_macs"] += 256 * k
assert (ledger["work_count"], totals["tx_bytes"], totals["rx_bytes"]) == (
    48, ledger["tx_bytes"], ledger["rx_bytes"])
totals["min_tx_beats"] = totals["tx_bytes"] // 8
totals["ideal_k_time_ns"] = totals["k_vectors"] * 10
totals["historical_m6_cycles"] = {"steady": 195696, "stress": 244703}
totals["min_raw_ab_once_bytes"] = 32 * (2432 + 640) + 192 * (2432 + 640)
print(json.dumps(totals, indent=2))
