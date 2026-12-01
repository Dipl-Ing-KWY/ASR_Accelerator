"""Independent ordered-completion predicate exercise for both frozen BTT19 nodes."""
import importlib.util
import itertools
import json
from pathlib import Path

HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location(
    "publication_oracle", HERE.parents[1] / "20261201-u3-int8" / "raw" / "publication_oracle.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
ledger = json.loads((HERE.parents[1] / "20261201-u3-int8" / "raw" / "group-ledger.json").read_bytes())
ORDERS = list(itertools.permutations(("mm2s", "s2mm", "m6")))

def actual_for(group):
    return {"mm2s": (group["tx_bytes"], 0),
            "s2mm": (0, group["rx_bytes"]),
            "m6": (group["tx_bytes"], group["rx_bytes"])}

def exercise(groups, order_pair):
    oracle = module.CompletionOracle(groups)
    for i, (group, order) in enumerate(zip(groups, order_pair), 1):
        tag = 0x100 + i
        oracle.arm_rx(tag, group["rx_bytes"])
        oracle.start_m6()
        oracle.issue_tx()
        actual = actual_for(group)
        for source in order:
            oracle.completion(source, tag, *actual[source])
        oracle.ack()
    oracle.finish()
    assert oracle.published

def negative_cases(groups):
    first, second = groups
    oracle = module.CompletionOracle(groups)
    oracle.arm_rx(7, first["rx_bytes"])
    oracle.start_m6()
    oracle.issue_tx()
    actual = actual_for(first)
    oracle.completion("mm2s", 7, *actual["mm2s"])
    oracle.completion("s2mm", 7, *actual["s2mm"])
    module.reject(lambda: oracle.completion("m6", 7, first["tx_bytes"], first["rx_bytes"] - 8))
    oracle.completion("m6", 7, *actual["m6"])
    module.reject(lambda: oracle.completion("m6", 7, *actual["m6"]))
    oracle.ack()
    module.reject(lambda: oracle.completion("m6", 7, *actual["m6"]))  # late after ACK
    oracle.arm_rx(8, second["rx_bytes"])
    oracle.start_m6()
    oracle.issue_tx()
    module.reject(lambda: oracle.completion("s2mm", 7, *actual["s2mm"]))  # prior group in new binding
    oracle.cancel()
    module.reject(lambda: oracle.finish())
    assert not oracle.published

for node_index, label in ((0, "OUT"), (2, "FFN3")):
    groups = ledger["candidate_btt19"][node_index:node_index + 2]
    for pair in itertools.product(ORDERS, repeat=2):
        exercise(groups, pair)
    negative_cases(groups)
print("PASS publication predicate: both nodes × 6×6 adjacent-group order pairs = 72 full two-group cases")
print("PASS no-publication negatives per node: wrong length, duplicate, late/previous-group event, second-group cancel")
