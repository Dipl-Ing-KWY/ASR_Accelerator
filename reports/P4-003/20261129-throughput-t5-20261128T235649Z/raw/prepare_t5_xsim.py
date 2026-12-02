"""Prepare independent T5 oracle vectors and an exact source manifest for XSim."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    for arg in ("oracle","bundle","out"):
        parser.add_argument("--"+arg, required=True, type=Path)
    args = parser.parse_args()
    root = Path.cwd()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    ledger = json.loads((args.oracle / "ledger.json").read_text())
    packet = args.oracle / "input.bin"
    golden = args.oracle / "golden.bin"
    assert sha(packet) == ledger["input_sha256"] and sha(golden) == ledger["golden_sha256"]
    for source, step, dest in ((packet,8,"packet.hex"), (golden,4,"golden.hex")):
        data = source.read_bytes()
        with (out / dest).open("w",encoding="ascii") as handle:
            handle.writelines(f"{int.from_bytes(data[i:i+step],'little'):0{2*step}x}\n"
                              for i in range(0,len(data),step))
    with (out / "schedule.txt").open("w",encoding="ascii") as handle:
        for i, work in enumerate(ledger["works"]):
            handle.write(f"{1+i//24} {i%24} {work['tx_offset']//8} "
                         f"{work['tx_bytes']} {work['rx_offset']//4}\n")
    assert len(ledger["works"]) == 48
    rtl = root / "pl/rtl"
    sources = [args.bundle / f for f in ("generated/p1006_reference_constants.sv",
                                         "control/m6_control_params_pkg.sv", "control/m6_t5_cache_rom.sv")]
    sources += [x for folder in ("control","dataflow","compute")
                for x in sorted((rtl / folder).glob("*.sv"))]
    sources += [rtl / "integration/navigator_projection_core.sv", root / "pl/tb/integration/tb_t5_projection_m6.sv"]
    data = {"source_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "sources":{str(p.resolve()):sha(p) for p in sources},
            "input_sha256":sha(packet),"golden_sha256":sha(golden),
            "oracle_ledger_sha256":sha(args.oracle / "ledger.json")}
    (out / "fixture.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
