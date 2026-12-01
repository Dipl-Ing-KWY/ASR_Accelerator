"""Check the simulator's event accounting against the independent U0a oracle."""
import argparse
import json
from pathlib import Path


FIELDS = (
    "cycle gap busy idle only_load load_and_mac only_mac drain collect transmit "
    "rx_fire rx_blocked rx_starved tx_fire tx_blocked tx_starved "
    "mac_fire mac_blocked mac_starved commits results macs parameter_bytes a_bytes b_bytes"
).split()
PHASES = FIELDS[3:10]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oracle", type=Path)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    oracle = json.loads(args.oracle.read_bytes())
    summary = {}
    for log in args.logs:
        lines = log.read_text(encoding="utf-8").splitlines()
        records = [dict(zip(FIELDS, map(int, line.split()[1:]), strict=True))
                   for line in lines if line.startswith("U0_WORK ")]
        assert len(records) == len(oracle["works"]) == 48
        assert sum(line.startswith("PASS T5_WORK ") for line in lines) == 48
        previous = None
        for trace, expected in zip(records, oracle["works"]):
            assert trace["busy"] == sum(trace[k] for k in PHASES)
            if previous is not None:
                assert trace["cycle"] - previous == trace["gap"] + trace["busy"] + 1
            previous = trace["cycle"]
            k = expected["k"]
            assert (trace["commits"], trace["mac_fire"], trace["macs"]) == (k, k, 256*k)
            assert trace["only_mac"] + trace["load_and_mac"] == k
            assert trace["parameter_bytes"] == 8
            assert trace["a_bytes"] == (16*k if expected["mode"] == "FILL" else 0)
            assert trace["b_bytes"] == 16*k
            assert trace["a_bytes"] + trace["b_bytes"] + 8 == expected["tx_bytes"]
            assert trace["rx_fire"] * 8 == expected["tx_bytes"]
            assert trace["results"] * 4 == trace["tx_fire"] * 8 == expected["rx_bytes"]
        totals = {k: sum(record[k] for record in records) for k in FIELDS[1:]}
        finals = [line for line in lines if line.startswith("PASS T5_COMPLETE ")]
        assert len(finals) == 1
        assert f" m6={totals['busy']} " in finals[0]
        summary[log.stem] = totals
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
