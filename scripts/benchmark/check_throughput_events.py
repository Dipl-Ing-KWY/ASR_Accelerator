#!/usr/bin/env python3
"""Count independent throughput events from pre-edge JSONL trace samples."""
import argparse
from collections import Counter
import json
from pathlib import Path


def tally(samples):
    periods, events = Counter(), Counter()
    previous = None
    for edge, sample in enumerate(samples):
        if sample["edge"] != edge:
            raise ValueError(f"nonconsecutive edge {sample['edge']}, expected {edge}")
        periods[sample["phase"]] += 1
        reset, drop = sample.get("reset", False), sample.get("drop", False)
        axis = sample.get("axis", {})
        for channel in ("input", "output"):
            item = axis.get(channel)
            if item is None:
                continue
            valid, ready = item["valid"], item["ready"]
            if previous and not reset and not previous.get("reset", False):
                prior = previous.get("axis", {}).get(channel, {})
                if prior.get("valid") and not prior.get("ready"):
                    can_retract = channel == "input" and drop
                    if not can_retract and (not valid or item["payload"] != prior["payload"]):
                        raise ValueError(f"{channel} changed under stall at edge {edge}")
            if valid and ready:
                keep = item["payload"]["keep"]
                kind = "drop" if channel == "input" and drop else item["role"]
                events[f"{channel}.{kind}.beats"] += 1
                events[f"{channel}.{kind}.bytes"] += keep.bit_count()
            elif valid:
                events[f"{channel}.stall"] += 1
            elif ready:
                events[f"{channel}.empty"] += 1
        names = set(sample.get("events", []))
        if len(names) != len(sample.get("events", [])):
            raise ValueError(f"duplicate event at edge {edge}")
        events.update(names)
        if "ram_write" in names and "mac_fire" in names:
            events["load_mac_overlap"] += 1
        if names.intersection({"mac_fire", "commit", "ram_write"}) and (reset or drop):
            raise ValueError(f"effective event during reset/stop at edge {edge}")
        previous = sample
    return dict(exclusive_cycles=dict(periods), events=dict(events))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    with args.trace.open(encoding="utf-8") as stream:
        print(json.dumps(tally(json.loads(line) for line in stream), indent=2))


if __name__ == "__main__":
    main()

