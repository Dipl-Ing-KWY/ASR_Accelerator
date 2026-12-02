"""Independent M5 publication criterion for BTT19 group failures.

This reference model intentionally treats any contradiction in the active
group as a terminal first error. Later successful DMA/M6 completions cannot
repair the group or make the projection publishable.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Group:
    tx_bytes: int
    rx_bytes: int


class PublicationOracle:
    def __init__(self, groups):
        self.groups = tuple(groups)
        self.index = 0
        self.active = False
        self.first_error = None
        self.events = {}
        self.successful_groups = 0
        self.published = False

    def arm(self):
        if self.first_error is not None or self.published:
            return False
        if self.active or self.index >= len(self.groups):
            return self._fail("invalid arm state")
        self.active = True
        self.events.clear()
        return True

    def event(self, source, tx_bytes, rx_bytes):
        if self.first_error is not None or not self.active:
            return False
        group = self.groups[self.index]
        expected = {
            "mm2s": (group.tx_bytes, 0),
            "s2mm": (0, group.rx_bytes),
            "m6": (group.tx_bytes, group.rx_bytes),
        }
        if source not in expected or (tx_bytes, rx_bytes) != expected[source]:
            return self._fail("invalid source or actual length mismatch")
        if source in self.events:
            if self.events[source] == (tx_bytes, rx_bytes):
                return True  # Exact duplicate completion is idempotent.
            return self._fail("contradictory duplicate completion")
        self.events[source] = (tx_bytes, rx_bytes)
        return True

    def ack(self):
        if self.first_error is not None or not self.active:
            return False
        if set(self.events) != {"mm2s", "s2mm", "m6"}:
            return self._fail("ACK before all exact completions")
        self.active = False
        self.index += 1
        self.successful_groups += 1
        return True

    def finish(self):
        if self.first_error is not None or self.active or self.index != len(self.groups):
            return False
        self.published = True
        return True

    def _fail(self, reason):
        if self.first_error is None:
            self.first_error = reason
        self.active = False
        self.events.clear()
        return False


def all_success(oracle, group):
    assert oracle.arm()
    assert oracle.event("mm2s", group.tx_bytes, 0)
    assert oracle.event("mm2s", group.tx_bytes, 0)
    assert oracle.event("s2mm", 0, group.rx_bytes)
    assert oracle.event("m6", group.tx_bytes, group.rx_bytes)
    assert oracle.ack()


def main():
    groups = (Group(505_952, 12_288), Group(505_952, 12_288))

    # Positive control: exact group completion allows the whole projection.
    good = PublicationOracle(groups)
    for group in groups:
        all_success(good, group)
    assert good.finish() and good.published and good.successful_groups == 2

    # Required M5 negative: group 0 is private and acknowledged; a short RX
    # in the final group latches a terminal error even if corrected success
    # callbacks arrive later. The whole job still publishes zero bytes.
    bad = PublicationOracle(groups)
    all_success(bad, groups[0])
    assert bad.successful_groups == 1 and not bad.published
    assert bad.arm()
    assert bad.event("mm2s", groups[1].tx_bytes, 0)
    assert not bad.event("s2mm", 0, groups[1].rx_bytes - 8)
    assert bad.first_error == "invalid source or actual length mismatch"
    assert not bad.event("s2mm", 0, groups[1].rx_bytes)
    assert not bad.event("mm2s", groups[1].tx_bytes, 0)
    assert not bad.event("m6", groups[1].tx_bytes, groups[1].rx_bytes)
    assert not bad.ack()
    assert not bad.arm()
    assert not bad.finish()
    assert not bad.published and bad.successful_groups == 1

    print("PASS positive exact two-group publication")
    print("PASS exact duplicate completion is idempotent and contributes no extra vote")
    print("PASS final-group short RX latches first error; later success cannot ACK/publish")
    print("RESULT: private_group_acks=1 external_published_bytes=0")


if __name__ == "__main__":
    main()
