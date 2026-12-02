#!/usr/bin/env python3
"""Run the T3 complete-work scoreboard on exact T0a W8 packet slices."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-root", type=Path, default=Path("."))
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--ledger", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--overlap", action="store_true")
    ap.add_argument("--stress", action="store_true")
    ap.add_argument("--prepare-only", action="store_true")
    args = ap.parse_args()
    frozen = json.loads(args.ledger.read_text())["inputs_and_golden_sha256"]
    args.out.mkdir(parents=True, exist_ok=False)
    def check(path):
        expected = frozen[str(path)]
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"fixture hash mismatch: {path}")
    def create_fixture(packet, golden, meta):
        tx_index = gold_index = 0
        for name in ("p1", "p2"):
            folder = args.bundle / name
            src = [folder / p for p in ("schedule.json", "input_packets.bin", "output_packets.bin")]
            for path in src:
                check(path)
            schedule = json.loads(src[0].read_text())
            tx, rx = (path.read_bytes() for path in src[1:])
            k = schedule["gemm"]["k"]
            for work in schedule["works"]:
                start = work["tx_slot_offset"]
                payload = tx[start:start+work["input_bytes"]]
                offset = work["work_id"] * 1024
                output = rx[offset:offset+1024]
                meta.write(f"{work['m0']} {work['n0']} {k} {tx_index} {len(payload)//8} {gold_index}\n")
                packet.writelines(f"{int.from_bytes(payload[i:i+8],'little'):016x}\n" for i in range(0,len(payload),8))
                golden.writelines(f"{int.from_bytes(output[i:i+4],'little'):08x}\n" for i in range(0,len(output),4))
                tx_index += len(payload)//8
                gold_index += 256
        assert (tx_index, gold_index) == (294960, 12288)
    names = ["packet.hex", "golden.hex", "works.txt"]
    packet_path, gold_path, meta_path = [args.out/p for p in names]
    with packet_path.open("w") as packet, gold_path.open("w") as golden, meta_path.open("w") as meta:
        create_fixture(packet,golden,meta)
    constants = args.bundle / "generated/p1006_reference_constants.sv"
    check(constants)
    rtl = args.source_root / "pl/rtl"
    dataflow = [rtl/"dataflow"/f"{part}.sv" for part in ("tile_ram","operand_reader","m7_projection_feed",
        "m7_projection_feed_overlap","result_store","axis_tx_packer","m7_projection_work")]
    compute = list(sorted((rtl/"compute").glob("*.sv")))
    tb = Path("pl/tb/dataflow/tb_t3_work_replay.sv").resolve()
    image = args.out/"sim.vvp"
    compile_cmd = ["iverilog","-g2012","-s","tb_t3_work_replay",
        f"-Ptb_t3_work_replay.OVERLAP_LOAD={int(args.overlap)}","-o",str(image),
        *map(str,[constants,*dataflow,*compute,tb])]
    run_cmd = ["vvp",str(image),f"+packet={packet_path.as_posix()}",
        f"+gold={gold_path.as_posix()}",f"+schedule={meta_path.as_posix()}"]
    if args.stress:
        run_cmd.append("+STRESS")
    result = {"cwd":str(Path.cwd()), "command":[sys.executable,*sys.argv],
              "commit":subprocess.check_output(["git","-C",str(args.source_root),"rev-parse","HEAD"],text=True).strip(),
              "source_sha256":{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [constants,*dataflow,*compute,tb]},
              "steps":[]}
    if args.prepare_only:
        (args.out/"execution.json").write_text(json.dumps(result,indent=2)+"\n")
        return 0
    for cmd, name in [(compile_cmd,"compile"),(run_cmd,"simulation")]:
        with (args.out/f"{name}.log").open("w") as log:
            run = subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
        result["steps"].append({"command":cmd,"exit_code":run.returncode})
        (args.out/"execution.json").write_text(json.dumps(result,indent=2)+"\n")
        if run.returncode:
            return run.returncode
    text = (args.out/"simulation.log").read_text()
    if "PASS T3_COMPLETE works=48" not in text or text.count("PASS T3_WORK ") != 48:
        return 1
    print(text.splitlines()[-2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
