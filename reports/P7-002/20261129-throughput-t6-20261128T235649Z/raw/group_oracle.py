"""T6 host oracle for grouped fixed work and transactional job publication."""
import argparse
import hashlib
import json
from pathlib import Path

BTT_MAX = (1 << 17) - 1
SENTINEL = 0xA5


def stage_groups(works, size):
    assert size in (2, 3, 4)
    assert len(works) % size == 0
    return [works[i:i+size] for i in range(0,len(works),size)]


def execute(groups, total, *, failed_group=None, stale_epoch=False, cancel=False):
    live_epoch = 7
    visible = bytearray([SENTINEL] * total)
    if cancel:
        return visible, False
    private = bytearray(total)
    received = set()
    for index, group in enumerate(groups):
        for work in group:
            epoch = live_epoch - 1 if stale_epoch and index == 0 else live_epoch
            tag = work["work_id"] + 1
            start = (tag-1) * work["output_bytes"]
            if epoch != live_epoch or index == failed_group or tag in received:
                return visible, False
            data = work["payload"]
            assert start + len(data) <= total and len(data) == work["output_bytes"]
            private[start:start+len(data)] = data
            received.add(tag)
    assert len(received) == sum(map(len,groups))
    visible[:] = private
    return visible, True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--ledger", required=True, type=Path)
    args = parser.parse_args()
    hashes = json.loads(args.ledger.read_text())["inputs_and_golden_sha256"]
    results = {}
    for folder in ("p1","p2"):
        path = args.bundle / folder
        inputs = []
        for name in ("schedule.json","output_packets.bin"):
            src = path / name
            data = src.read_bytes()
            assert hashlib.sha256(data).hexdigest() == hashes[str(src)]
            inputs.append(data)
        schedule = json.loads(inputs[0])
        raw = inputs[1]
        works = schedule["works"]
        for item in works:
            size = item["output_bytes"]
            j = item["work_id"] * size
            item["payload"] = raw[j:j+size]
            assert 0 < item["input_bytes"] <= BTT_MAX
        for size in (2,3,4):
            groups = stage_groups(works, size)
            out, ok = execute(groups,len(raw))
            assert ok and out == raw
            failures = [{"failed_group":i} for i in (0,len(groups)//2,len(groups)-1)]
            failures += [{"stale_epoch":True},{"cancel":True}]
            for case in failures:
                out, ok = execute(groups,len(raw),**case)
                assert not ok and out==bytearray([SENTINEL]*len(raw))
                out, ok = execute(groups,len(raw))
                assert ok and out == raw
            results[f"{folder}/{size}"] = {"groups":len(groups),"tx_logical_bd":len(works),
                "rx_logical_bd":len(works),
                "max_group_tx_bytes":max(sum(w["input_bytes"] for w in g) for g in groups),
                "single_btt_limit":BTT_MAX,"physical_irq_and_doorbell":"NOT_MEASURED"}
    print(json.dumps(results,indent=2))


if __name__ == "__main__":
    main()
