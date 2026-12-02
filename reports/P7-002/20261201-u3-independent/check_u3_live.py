"""Bind a live U3 group to independent frozen vectors and physical completion."""
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
vectors = json.loads(Path(__file__).with_name("group-vectors-reconciled.json")
                     .read_text(encoding="utf-8"))["group"]
rows = (root / "dmesg.log").read_text(encoding="utf-8").splitlines()
run = sys.argv[2] if len(sys.argv) > 2 else "u3_live_01"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def markers(event):
    pattern = re.compile(rf"\bASR_U3_BTT17(?:_TRACE)? {run} {event}(?: |$)")
    result = []
    for line in rows:
        match = pattern.search(line)
        if match:
            result.append(dict(word.split("=", 1) for word in line[match.end():].split()
                               if "=" in word))
    return result


def single(event):
    records = markers(event)
    require(len(records) == 1, f"expected one {event}, got {len(records)}")
    return records[0]


def irq_counts(path):
    counters = {}
    for line in path.read_text().splitlines():
        match = re.match(r"^\s*\d+:\s+([0-9 ]+?)\s+GIC-0\s+(61|62|63)\s+", line)
        if match:
            irq = int(match[2])
            require(irq not in counters, f"duplicate GIC IRQ {irq}")
            counters[irq] = sum(map(int, match[1].split()))
    return counters


def sys_counts(path):
    result = {}
    for line in path.read_text().splitlines():
        hardware, linux, values = line.split(maxsplit=2)
        key = (int(hardware), int(linux))
        require(key not in result, "duplicate IRQ descriptor")
        result[key] = sum(map(int, values.replace(",", " ").split()))
    return result


for filename, expected in (("fclk-test.txt", 100000000), ("fclk-restored.txt", 50000000)):
    reading = (root / filename).read_text()
    actual = int(re.search(r"actual_hz=(\d+)", reading)[1])
    require(abs(actual - expected) <= 10 and "gate=0x00000000" in reading, filename)
require((root / "diagnostic.exit").read_text().strip() == "0", "diagnostic exit")
require((root / "restore.result").read_text().strip() == "RESTORED_T5_IDLE", "board restoration")
require(not markers("QUARANTINE") and not markers("FAIL") and
        not markers("IRQ_(?:BAD|DUP)"), "unexpected failure, quarantine, or late IRQ")
vector = single("VECTOR")
require(vector["group_tx_sha256"] == vectors["tx_sha256"] and
        vector["group_rx_sha256"] == vectors["rx_golden_sha256"] and
        int(vector["tx_bytes"]) == 116752 and int(vector["rx_bytes"]) == 2048,
        "device vector identity differs from independent host reconciliation")
generation = single("JOB_GEN")
require(int(generation["value"], 16) > 0 and generation["readback"] == "1", "generation")
arm, start, send = (single(event) for event in ("ARM", "START", "TX_ISSUE"))
require(int(arm["ns"]) <= int(start["ns"]) <= int(send["ns"]), "ARM, START, MM2S order")
events = markers("EVENT")
require(len(events) == 3 and {row["kind"] for row in events} == {"TX", "RX", "PL"},
        "expected one callback per DMA channel and one registered M6 IRQ")
for row in events:
    require(row["tag"] == start["tag"] and row["epoch"] == start["epoch"], "tag/epoch")
    if row["kind"] != "PL":
        require(row["valid"] == "1" and row["result"] == "0" and row["duplicate"] == "0",
                "DMA result")
    else:
        require(int(row["irq"], 16) == 1 and int(row["error"], 16) == 0 and
                row["in"] == "116752" and row["out"] == "2048", "M6 DONE")
observed = single("OBSERVED")
require(all(observed[field] == "1" for field in
            ("tx_dma_complete", "tx_callback", "rx_dma_complete", "rx_callback")),
        "DMA completion readback")
require(int(observed["rx_actual_btt"]) == 2048 and int(observed["m6_cycles"]) > 0 and
        int(observed["m6_elapsed_ns"]) > 0, "observed lengths and cycles")
done = single("(?:OUT|GROUP_COMPLETE)")
require(done["work"] == "2147483648" and done["in"] == "116752" and done["out"] == "2048"
        and done["actual"] == "2048" and
        all(done[field] == "1" for field in ("start", "armed", "tx", "rx", "m6",
                                             "golden", "guards", "pass")),
        "group output or guard comparison")
require(single("FINAL_STOP")["pass"] == "1", "safe stop")
single("PASS")
before, after = [irq_counts(root / f"irq-{phase}.txt") for phase in ("before", "after")]
require(all(irq in before and irq in after and after[irq] - before[irq] == 1 for irq in (61, 62)),
        "physical MM2S/S2MM interrupt counts")
sys_before, sys_after = [sys_counts(root / f"sys-irq-{phase}.txt")
                         for phase in ("before", "after")]
m6_deltas = [sys_after[key] - value for key, value in sys_before.items()
             if key[0] == 63 and key in sys_after]
if 63 in before and 63 in after:
    m6_deltas.append(after[63] - before[63])
require(all(delta == 1 for delta in m6_deltas), "independent M6 physical IRQ count")
reset = markers("RESET_STATE")
require(len(reset) == 2, "expected initial and reset register readbacks")
result = {"status": "PASS", "run_id": run, "vector": vector, "group_starts": 1,
          "input_bytes": 116752, "output_bytes": 2048,
          "physical_dma_irq_delta": {"61": 1, "62": 1}, "m6_irq_events": 1,
          "independent_m6_irq_delta": m6_deltas or None,
          "m6_cycles": int(observed["m6_cycles"]),
          "start_to_completion_readback_ns": int(observed["m6_elapsed_ns"]),
          "completion_rows": events, "reset_state": reset}
print(json.dumps(result, indent=2))
