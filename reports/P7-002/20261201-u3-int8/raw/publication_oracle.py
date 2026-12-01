"""Independent U3 host predicate for per-group completion and whole-job publication."""
import json
from pathlib import Path


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


class CompletionOracle:
    def __init__(self, groups):
        self.groups = groups
        self.group = 0
        self.events = {}
        self.stage = "idle"
        self.published = False

    def arm_rx(self, tag, rx_capacity):
        require(self.stage == "idle" and self.group < len(self.groups), "cannot arm group")
        require(tag > 0 and rx_capacity >= self.groups[self.group]["rx_bytes"], "RX capacity/tag")
        self.tag = tag
        self.events = {}
        self.stage = "rx-armed"

    def start_m6(self):
        require(self.stage == "rx-armed", "M6 must start after S2MM")
        self.stage = "m6-started"

    def issue_tx(self):
        require(self.stage == "m6-started", "MM2S requires current START")
        self.stage = "collecting"

    def completion(self, source, tag, tx, rx):
        require(self.stage == "collecting" and tag == self.tag, "stale or inactive completion")
        require(source not in self.events, "duplicate completion")
        group = self.groups[self.group]
        expected = {"mm2s": (group["tx_bytes"], 0),
                    "s2mm": (0, group["rx_bytes"]),
                    "m6": (group["tx_bytes"], group["rx_bytes"])}
        require(source in expected and (tx, rx) == expected[source], "actual length")
        self.events[source] = (tx, rx)

    def ack(self):
        require(self.stage == "collecting" and len(self.events) == 3, "missing three-way completion")
        self.group += 1
        self.stage = "idle"

    def cancel(self):
        require(not self.published, "already published")
        self.stage = "cancelled"

    def finish(self):
        require(self.stage == "idle" and self.group == len(self.groups), "job not fully complete")
        self.published = True


def reject(fn):
    try:
        fn()
    except Rejected:
        pass
    else:
        raise AssertionError("independent oracle unexpectedly accepted case")


def main():
    data = json.loads((Path(__file__).parent / "group-ledger.json").read_bytes())
    groups = data["candidate_btt19"][:2]
    oracle = CompletionOracle(groups)
    reject(oracle.issue_tx)
    reject(oracle.start_m6)
    reject(lambda: oracle.arm_rx(7, groups[0]["rx_bytes"]-8))
    for index, group in enumerate(groups, 7):
        tx, rx = group["tx_bytes"], group["rx_bytes"]
        reject(oracle.finish)
        oracle.arm_rx(index, rx)
        reject(oracle.issue_tx)
        oracle.start_m6()
        oracle.issue_tx()
        reject(oracle.ack)
        reject(lambda: oracle.completion("m6", index-1, tx, rx))
        reject(lambda: oracle.completion("s2mm", index, 0, rx-8))
        oracle.completion("m6", index, tx, rx)
        reject(lambda: oracle.completion("m6", index, tx, rx))
        oracle.completion("mm2s", index, tx, 0)
        oracle.completion("s2mm", index, 0, rx)
        oracle.ack()
    oracle.finish()
    assert oracle.published

    cancelled = CompletionOracle(groups)
    first, last = groups
    cancelled.arm_rx(11, first["rx_bytes"])
    cancelled.start_m6()
    cancelled.issue_tx()
    cancelled.completion("mm2s", 11, first["tx_bytes"], 0)
    cancelled.completion("m6", 11, first["tx_bytes"], first["rx_bytes"])
    cancelled.completion("s2mm", 11, 0, first["rx_bytes"])
    cancelled.ack()
    cancelled.arm_rx(12, last["rx_bytes"])
    cancelled.start_m6()
    cancelled.issue_tx()
    cancelled.cancel()
    reject(lambda: cancelled.completion("m6", 12, last["tx_bytes"], last["rx_bytes"]))
    reject(cancelled.finish)
    assert not cancelled.published
    print("PASS independent U3 ordered submission and whole-job publication predicate")


if __name__ == "__main__":
    main()
