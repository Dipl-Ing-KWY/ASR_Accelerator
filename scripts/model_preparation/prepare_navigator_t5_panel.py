"""Prepare the opt-in fixed T5 panel-cache replay from a frozen W8 16x16 bundle."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from compile_work_schedule import align
from prepare_ffn_batch import identify, sha256, write_json

PROFILE_ID = "navigator-xc7z020-w8-16x16-k64-apanel-v1"
IDENTITIES = {"ABI_VERSION":0x80000002,"BUILD_ID":0xF6050001,"CONFIG_ID":0xF6050301}
SOURCE_MANIFEST_SHA = "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde"
FILL, HIT = 1, 2


def strip_repeated_a(source, tx):
    out = bytearray()
    for work in source["works"]:
        mode = FILL if work["work_id"] in (0, 12) else HIT
        if work["n0"] != 16 * (work["work_id"] % 12) or work["m0"] != 16 * (work["work_id"] // 12):
            raise ValueError("unsupported work order")
        old_start = work["tx_slot_offset"]
        new_start = len(out)
        removed = 0
        segments = []
        for entry in work["segments"]:
            length = entry["storage_bytes"]
            if mode == HIT and entry["role"] == "A":
                removed += length
                continue
            start = old_start + entry["byte_offset"]
            out.extend(tx[start:start+length])
            segments.append({**entry, "byte_offset":len(out) - new_start - length})
        length = len(out) - new_start
        if length != work["input_bytes"] - removed or not 0 < length < 1 << 17 or length % 8:
            raise ValueError("cache packet size mismatch")
        pitch = align(length, source["slot_alignment"])
        out.extend(bytes(pitch - length))
        work.update(segments=segments, tx_slot_offset=new_start, tx_slot_bytes=pitch, input_bytes=length,
                    cache_cmd=mode, job_last=int(work["work_id"] == 23))
    stage = source["staging"]
    stage.update(tx_bytes=len(out), total_bytes=len(out) + stage["rx_bytes"] + stage["logical_output_bytes"])
    source["layout_version"] = 3
    return out


def emit_rom(rows, registers, out):
    parts = [
        "module m6_t5_cache_rom (",
        "    input wire logic [31:0] block_id, shape_id, work_id,",
        "    output logic [3:0] row,",
        "    output wire logic [31:0] job_gen_lo_addr, job_gen_hi_addr",
        ");",
        f"  assign job_gen_lo_addr = 32'h{registers['JOB_GEN_LO']['offset']:x};",
        f"  assign job_gen_hi_addr = 32'h{registers['JOB_GEN_HI']['offset']:x};",
        "  // Packed result is {found, job_last, cache_cmd[1:0]}.",
        "  always_comb begin",
        "    case ({block_id,shape_id,work_id})",
    ]
    c = ["#pragma once", "#define ASR_T5_CACHE_CMD_FILL 1", "#define ASR_T5_CACHE_CMD_HIT 2",
         "struct asr_t5_cache_row { unsigned block_id, shape_id, work_id, cache_cmd, job_last; };",
         "static const struct asr_t5_cache_row asr_t5_cache_rows[] = {"]
    for row in rows:
        block, shape, work, cmd, last = (row[x] for x in ("block_id","shape_id","work_id","cache_cmd","job_last"))
        parts.append(f"      {{32'd{block},32'd{shape},32'd{work}}}: row=4'd{8+4*last+cmd};")
        c.append(f"    {{ {block}, {shape}, {work}, {cmd}, {last} }},")
    parts += ["      default: row='0;", "    endcase", "  end", "endmodule"]
    c += ["};"]
    (out / "m6_t5_cache_rom.sv").write_text("\n".join(parts)+"\n",encoding="ascii")
    (out / "asr_t5_cache_params.h").write_text("\n".join(c)+"\n",encoding="ascii")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source-bundle", required=True, type=Path)
    ap.add_argument("--output-dir", required=True, type=Path)
    args = ap.parse_args()
    source, out = args.source_bundle, args.output_dir
    manifest_path = source / "manifest.json"
    if sha256(manifest_path) != SOURCE_MANIFEST_SHA:
        raise ValueError("unexpected W8 source candidate")
    manifest = json.loads(manifest_path.read_text())
    for name, expected in manifest["generated_files"].items():
        if sha256(source / name) != expected["sha256"]:
            raise ValueError(f"source candidate mismatch: {name}")
    out.mkdir(parents=True, exist_ok=False)
    profile = json.loads((source / "schedule_profile.json").read_text())
    profile.update(profile_id=PROFILE_ID, layout_version=3, deployable=False, a_panel_cache=True)
    write_json(out / "schedule_profile.json", profile)
    control = json.loads((source / "control_profile.json").read_text())
    control.update(profile_id=PROFILE_ID, task_id="P4-003", purpose="T5 A panel cache candidate",
                   normative_specification="T5 contract v1.0")
    control["constants"].update(IDENTITIES)
    for key, value in IDENTITIES.items():
        control["registers"][key]["reset"] = value
    for name, addr in (("JOB_GEN_LO",0x50),("JOB_GEN_HI",0x54)):
        control["registers"][name] = {"offset":addr,"access":"RW","mask":0xFFFFFFFF,"reset":0}
    control_by_id = {(x["block_id"],x["shape_id"],x["work_id"]): x for x in control["works"]}
    tx_total, rx_total = 0, 0
    for block_id, block in enumerate(("p1","p2"), 1):
        path = source / block
        dest = out / block
        dest.mkdir()
        data = json.loads((path / "schedule.json").read_text())
        if data["tile"] != {"m":16,"n":16,"k":64} or len(data["works"]) != 24:
            raise ValueError("unexpected 16x16 source job geometry")
        packet = strip_repeated_a(data, (path / "input_packets.bin").read_bytes())
        for w in data["works"]:
            row = control_by_id[(block_id,1,w["work_id"])]
            row.update(cache_cmd=w["cache_cmd"],job_last=w["job_last"],expect_in_bytes=w["input_bytes"])
            tx_total += w["input_bytes"]
            rx_total += w["output_bytes"]
        write_json(dest / "schedule.json", data)
        (dest / "input_packets.bin").write_bytes(packet)
        shutil.copyfile(path / "output_packets.bin", dest / "output_packets.bin")
    rows = control["works"]
    if (len(rows),sum(x["cache_cmd"] == FILL for x in rows),tx_total,rx_total) != (48,4,1278336,49152):
        raise ValueError("unexpected A panel byte ledger")
    write_json(out / "work_table.json", rows)
    table_sha = sha256(out / "work_table.json")
    control.update(projection_candidate_manifest_sha256=table_sha,projection_bundle_sha256=table_sha)
    write_json(out / "control_profile.json", control)
    subprocess.run([sys.executable,str(Path(__file__).with_name("generate_m6_control_profile.py")),
                    "--profile",str(out / "control_profile.json"),"--output-dir",str(out / "control")],check=True)
    emit_rom(rows, control["registers"], out / "control")
    shutil.copytree(source / "generated", out / "generated")
    files = {p.relative_to(out).as_posix():identify(p) for p in sorted(out.rglob("*")) if p.is_file()}
    write_json(out / "manifest.json", {"schema_version":1,"profile_id":PROFILE_ID,"layout_version":3,
               "deployable":False,"hardware_validation":"NOT_RUN","state":"REFERENCE_READY",
               "source_w8_bundle":identify(manifest_path),"work_table_sha256":table_sha,
               "identities":IDENTITIES,"tx_bytes":tx_total,"rx_bytes":rx_total,"generated_files":files})
    print(f"PASS T5 generated bundle works={len(rows)} fill=4 hit=44 tx={tx_total} rx={rx_total}")


if __name__ == "__main__":
    main()
