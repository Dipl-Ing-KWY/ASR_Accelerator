"""Generate firmware and C work rows for the frozen T5 ARM32 diagnostic."""
import argparse
import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def emit(bundle, oracle, out):
    manifest_bytes = (bundle / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    if (manifest["profile_id"] != "navigator-xc7z020-w8-16x16-k64-apanel-v1"
            or manifest["deployable"] is not False):
        raise ValueError("expected the test-only T5 profile")
    control_bytes = (bundle / "control_profile.json").read_bytes()
    control = json.loads(control_bytes)
    table = (bundle / "work_table.json").read_bytes()
    if sha(table) != manifest["work_table_sha256"] or json.loads(table) != control["works"]:
        raise ValueError("T5 ROM/work table identity mismatch")
    identity = control["constants"]
    if tuple(identity[x] for x in ("ABI_VERSION", "BUILD_ID", "CONFIG_ID")) != (0x80000002, 0xF6050001, 0xF6050301):
        raise ValueError("incorrect M6 identity")
    expected = json.loads(oracle.read_bytes())
    image, tx_stream, rx_stream = bytearray(), bytearray(), bytearray()
    rows = {}
    aggregate_meta, aggregates = {}, {}
    for block, name in enumerate(("out", "ffn3"), 1):
        folder = bundle / f"p{block}"
        def product(filename):
            path = folder / filename
            data = path.read_bytes()
            if sha(data) != manifest["generated_files"][f"p{block}/{filename}"]["sha256"]:
                raise ValueError(f"bundle hash mismatch: {path}")
            return data
        schedule = json.loads(product("schedule.json"))
        tx, rx = map(product, ("input_packets.bin", "output_packets.bin"))
        aggregate = bytearray(24576)
        work_rows = []
        for i, item in enumerate(schedule["works"]):
            m, n = item["m0"], item["n0"]
            length = item["input_bytes"]
            fill = i in (0, 12)
            row = control["works"][(block-1)*24+i]
            if (item["work_id"], m, n, item["m_valid"], item["n_valid"], item["output_bytes"],
                item["cache_cmd"], item["job_last"]) != (i, (i//12)*16, (i%12)*16, 16, 16, 1024, 1 if fill else 2, int(i==23)):
                raise ValueError(f"unsupported work geometry {block}/{i}")
            if (row["block_id"], row["shape_id"], row["work_id"], row["expect_in_bytes"],
                row["expect_out_bytes"], row["cache_cmd"], row["job_last"]) != (block, 1, i, length, 1024, item["cache_cmd"], item["job_last"]):
                raise ValueError(f"control work binding mismatch {block}/{i}")
            tx_offset = item["tx_slot_offset"]
            packet = tx[tx_offset:tx_offset+length]
            result = rx[i*1024:(i+1)*1024]
            if len(packet) != length or length > 131071 or len(result) != 1024:
                raise ValueError("malformed packet lengths")
            address = len(image)
            image.extend(packet)
            image.extend(result)
            tx_stream.extend(packet)
            rx_stream.extend(result)
            for j in range(16):
                dst = ((m+j)*192+n)*4
                aggregate[dst:dst+64] = result[j*64:(j+1)*64]
            work_rows.append((block,1,i,length,1024,address,address+length,m,n,16,16,item["cache_cmd"],item["job_last"]))
        if len(work_rows) != 24:
            raise ValueError("unexpected work count")
        rows[name] = work_rows
        aggregate_meta[name] = {"offset":len(image),"bytes":len(aggregate),"sha256":sha(aggregate)}
        aggregates[name] = aggregate
        image.extend(aggregate)
    if (len(tx_stream), len(rx_stream), sha(tx_stream), sha(rx_stream)) != (
        expected["tx_bytes"], expected["rx_bytes"], expected["input_sha256"], expected["golden_sha256"]):
        raise ValueError("firmware bytes differ from independent reference")
    out.mkdir(parents=True,exist_ok=False)
    fw = "navigator_t5_projection_full_replay_v1.bin"
    (out/fw).write_bytes(image)
    (out/"control_profile.json").write_bytes(control_bytes)
    (out/"t5-oracle-ledger.json").write_bytes(oracle.read_bytes())
    for name, aggregate in aggregates.items():
        (out/f"{name}_aggregate_expected.bin").write_bytes(aggregate)
    constants = {"REPLAY_FW_NAME":f'"asr/{fw}"',"REPLAY_FW_SHA256":f'"{sha(image)}"',
                 "REPLAY_MANIFEST_SHA256":f'"{sha(manifest_bytes)}"',
                 "REPLAY_VALIDATION_SHA256":f'"{sha(oracle.read_bytes())}"',
                 "REPLAY_CONTROL_PROFILE_SHA256":f'"{sha(control_bytes)}"',
                 "REPLAY_FW_BYTES":f"{len(image)}u","ARRAY_SIDE":"16u","M_ROWS":"32u",
                 "N_COLS":"192u","TILE_BYTES":"1024u","OUT_K":"2432u","FFN3_K":"640u",
                 "T5_PANEL_CACHE":"1"}
    defs=["#pragma once"]+[f"#define ASR_P4_FULL_{k} {v}" for k,v in constants.items()]
    for name, work_rows in rows.items():
        prefix="ASR_P4_FULL_"+name.upper()
        block=aggregate_meta[name]
        defs.extend([f"#define {prefix}_WORK_COUNT 24u",
                     f"#define {prefix}_AGGREGATE_OFFSET {block['offset']}u",
                     f"#define {prefix}_AGGREGATE_BYTES {block['bytes']}u",
                     f'#define {prefix}_AGGREGATE_SHA256 "{block["sha256"]}"',
                     f"static const struct asr_full_replay_record asr_p4_full_{name}_records[] = {{"])
        defs.extend("    {"+", ".join(f"{v}u" for v in row)+"}," for row in work_rows)
        defs.append("};")
    (out/"asr_projection_full_replay_vectors_generated.h").write_text("\n".join(defs)+"\n",encoding="ascii",newline="\n")
    data={"firmware":fw,"sha256":sha(image),"bytes":len(image),"aggregate":aggregate_meta,
          "tx_bytes":len(tx_stream),"rx_bytes":len(rx_stream),"control_sha256":sha(control_bytes)}
    (out/"projection_full_replay_vectors.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("bundle","oracle","out"):
        parser.add_argument("--"+option,required=True,type=Path)
    args=parser.parse_args()
    emit(args.bundle,args.oracle,args.out)
