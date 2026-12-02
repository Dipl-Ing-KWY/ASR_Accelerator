"""Generate HAL tables only after validating the immutable P1-006 bundle."""
import argparse
import hashlib
import json
from pathlib import Path

from compile_work_schedule import ROOT
from validate_bundle import validate_bundle


def render(root, manifest, aliases=None):
    lines = ["// Generated from a validated P1-006 bundle; do not edit."]
    for block in manifest["blocks"]:
        source = block["name"]
        name = aliases[source] if aliases else source
        schedule_name = source + "/schedule.json"
        schedule = json.loads((root / schedule_name).read_text(encoding="utf-8"))
        dims, tile, staging = schedule["gemm"], schedule["tile"], schedule["staging"]
        first = schedule["works"][0]
        # Phase positions and K tails are identical across all work entries; M/N
        # validity belongs to each Work and is applied at packing time.
        phases = first["segments"][1:]
        for work in schedule["works"]:
            other = work["segments"][1:]
            keys = ("role", "k0", "byte_offset", "payload_bytes", "storage_bytes", "physical_dims")
            if len(other) != len(phases) or any(
                any(a[k] != b[k] for k in keys) or a["valid_dims"][1 if a["role"] == "A" else 0] != b["valid_dims"][1 if b["role"] == "A" else 0]
                for a, b in zip(phases, other)
            ):
                raise ValueError("work phase layouts differ")
        lines.append("static const Phase %s_phases[] = {" % name)
        for seg in phases:
            kv = seg["valid_dims"][1 if seg["role"] == "A" else 0]
            lines.append("    {%s, %d, %d, %d, %d}," % (
                "true" if seg["role"] == "A" else "false", seg["k0"], kv,
                seg["byte_offset"], seg["payload_bytes"]))
        lines.append("};")
        lines.append("static const Work %s_works[] = {" % name)
        for w in schedule["works"]:
            lines.append("    {%d, %d, %d, %d, %d, %d, %d}," % tuple(
                w[k] for k in ("tx_slot_offset", "input_bytes", "output_bytes", "m0", "n0", "m_valid", "n_valid")))
        lines.append("};")
        lines.append('static const Profile %s_profile = {%d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %s_works, sizeof(%s_works)/sizeof(%s_works[0]), %s_phases, sizeof(%s_phases)/sizeof(%s_phases[0]), "%s"};' % (
            name, dims["m"], dims["k"], dims["n"], dims["m"] * dims["k"], dims["k"] * dims["n"],
            tile["k"], tile["n"], first["segments"][0]["fields"][0]["byte_offset"],
            staging["tx_bytes"], staging["rx_bytes"], staging["logical_output_bytes"],
            name, name, name, name, name, name, manifest["files"][schedule_name]["sha256"]))
    return "\n".join(lines) + "\n"


def render_kernel(root, manifest):
    lines = ["/* Generated from the validated P1-006 schedules. */"]
    projections = []
    param_bytes = None
    fields = ("tx_slot_offset", "input_bytes", "output_bytes",
              "m0", "n0", "m_valid", "n_valid")
    for block in manifest["blocks"]:
        name = block["name"]
        relative = name + "/schedule.json"
        schedule = json.loads((root / relative).read_text(encoding="utf-8"))
        sizing = schedule["staging"]
        identity = bytes.fromhex(manifest["files"][relative]["sha256"])
        if param_bytes is None:
            param_bytes = schedule["works"][0]["segments"][0]["storage_bytes"]
        lines.append(f"static const struct asr_fixed_work asr_{name}_works[] = {{")
        for work in schedule["works"]:
            param = work["segments"][0]
            if param["byte_offset"] != 0 or param["storage_bytes"] != param_bytes:
                raise ValueError("inconsistent kernel PARAM layout")
            fields_text = ", ".join(f"{work[field]}U" for field in fields)
            lines.append(f"\t{{ {fields_text} }},")
        lines.append("};")
        projections.extend((
            "\t{",
            f"\t\t.projection_id = ASR_STAGING_PROJECTION_{name.upper()},",
            f"\t\t.tx_bytes = {sizing['tx_bytes']}U,",
            f"\t\t.rx_bytes = {sizing['rx_bytes']}U,",
            f"\t\t.aggregate_bytes = {sizing['logical_output_bytes']}U,",
            "\t\t.sha256 = { " + ", ".join(f"0x{byte:02x}" for byte in identity) + " },",
            f"\t\t.works = asr_{name}_works,",
            f"\t\t.work_count = {len(schedule['works'])}U,",
            "\t},",
        ))
    lines.insert(1, f"#define ASR_FIXED_PARAM_BYTES {param_bytes}U")
    lines.extend(("static const struct asr_fixed_projection asr_fixed_projections[] = {",
                  *projections, "};"))
    return "\n".join(lines) + "\n"


def render_codec(root, manifest):
    # Reuse the HAL generator's cross-work phase validation first.
    render(root, manifest)
    lines = metadata_header(root, manifest)
    lines.append("// Host codec metadata; do not edit.")
    for block in manifest["blocks"]:
        name = block["name"]
        schedule = json.loads((root / name / "schedule.json").read_text(encoding="utf-8"))
        tile, dims, works = schedule["tile"], schedule["gemm"], schedule["works"]
        segments = works[0]["segments"]
        phases = segments[1:]
        if len(phases) % 2 or any(w["input_bytes"] != works[0]["input_bytes"] for w in works):
            raise ValueError("inconsistent codec packet layout")
        lines.append("static const CodecSlice %s_codec_slices[] = {" % name)
        k_next = 0
        for i in range(0, len(phases), 2):
            a, b = phases[i:i+2]
            k_valid = a["valid_dims"][1]
            if (a["role"] != "A" or b["role"] != "B" or a["k0"] != k_next or
                    b["k0"] != k_next or b["valid_dims"][0] != k_valid or
                    a["physical_dims"] != [tile["m"], tile["k"]] or
                    b["physical_dims"] != [tile["k"], tile["n"]] or
                    a["byte_offset"] + a["payload_bytes"] > works[0]["input_bytes"] or
                    b["byte_offset"] + b["payload_bytes"] > works[0]["input_bytes"]):
                raise ValueError("invalid codec slice")
            lines.append("    {%d, %d, %d}," % (a["byte_offset"], b["byte_offset"], k_valid))
            k_next += k_valid
        if k_next != dims["k"]:
            raise ValueError("incomplete K reduction")
        lines.append("};")
        lines.append('static const CodecProfile %s_codec = {%d, %d, %d, %d, %d, %s_codec_slices, sizeof(%s_codec_slices)/sizeof(%s_codec_slices[0]), "%s"};' % (
            name, tile["m"], tile["k"], tile["n"],
            segments[0]["fields"][0]["byte_offset"], works[0]["input_bytes"],
            name, name, name, manifest["files"][name + "/schedule.json"]["sha256"]))
    return "\n".join(lines) + "\n"


def metadata_header(root, manifest):
    digest = hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest()
    lines = ["// Validated P1-006 manifest SHA-256: " + digest,
             "// Profile SHA-256: " + manifest["profile"]["sha256"],
             "// Shape config SHA-256: " + manifest["reference_config"]["sha256"]]
    for block in manifest["blocks"]:
        path = block["name"] + "/schedule.json"
        lines.append("// Schedule %s SHA-256: %s" % (block["name"], manifest["files"][path]["sha256"]))
    return lines


def block_weight_sha256(root, block, schedule):
    """Recover the fixed KxN weight bytes from packet segments independently."""
    dims = schedule["gemm"]
    weights = bytearray(dims["k"] * dims["n"])
    seen = bytearray(len(weights))
    packets = (root / block / "input_packets.bin").read_bytes()
    for work in schedule["works"]:
        packet_start = work["tx_slot_offset"]
        for segment in work["segments"]:
            if segment["role"] != "B":
                continue
            height, width = segment["valid_dims"]
            if width != work["n_valid"]:
                raise ValueError("weight segment N extent mismatch: " + block)
            for row in range(height):
                for col in range(width):
                    dst = (segment["k0"] + row) * dims["n"] + work["n0"] + col
                    src = packet_start + segment["byte_offset"] + row * width + col
                    value = packets[src]
                    if seen[dst] and weights[dst] != value:
                        raise ValueError("repeated weight tile differs: " + block)
                    weights[dst], seen[dst] = value, 1
    if not all(seen):
        raise ValueError("packet weights do not cover the fixed KxN matrix: " + block)
    return hashlib.sha256(weights).hexdigest()


def render_adapter(root, manifest):
    render(root, manifest)
    config_path = ROOT / manifest["reference_config"]["path"]
    config = json.loads(config_path.read_text(encoding="utf-8"))
    by_node = {block["node"]: block for block in config["blocks"]}
    if len(by_node) != len(config["blocks"]) or len(by_node) != len(manifest["blocks"]):
        raise ValueError("projection config node mapping is not unique")
    lines = metadata_header(root, manifest)
    lines.append("static const OpShape kOpShapes[] = {")
    for block in manifest["blocks"]:
        name = block["name"]
        if name not in ("out", "ffn3") or block["node"] not in by_node:
            raise ValueError("unsupported projection mapping")
        shape = by_node[block["node"]]
        schedule = json.loads((root / name / "schedule.json").read_text(encoding="utf-8"))
        a, b, y = shape["a_shape"], shape["b_shape"], shape["y_shape"]
        dims = schedule["gemm"]
        if (len(a) != 3 or len(b) != 2 or len(y) != 3 or
                any(type(v) is not int or v <= 0 for v in a + b + y) or
                a[0] * a[1] != dims["m"] or a[2] != dims["k"] or
                b != [dims["k"], dims["n"]] or y != [a[0], a[1], dims["n"]]):
            raise ValueError("shape config and validated schedule disagree")
        weight_sha = block_weight_sha256(root, name, schedule)
        if block.get("weight_sha256") != weight_sha:
            raise ValueError("fixed weight identity differs from packet-derived bytes: " + name)
        schedule_sha = manifest["files"][name + "/schedule.json"]["sha256"]
        lines.append('    {hal::Projection::%s, "%s", "%s", "%s", false, {%s}, {%s}, {%s}},' % (
            name, block["node"], weight_sha, schedule_sha,
            ", ".join(map(str, a)), ", ".join(map(str, b)), ", ".join(map(str, y))))
    lines.extend(("};", ""))
    return "\n".join(lines)


def validate_t5_bundle(root):
    """Validate the frozen, opt-in T5 generated profile before table emission."""
    root = Path(root)
    manifest_bytes = (root / "manifest.json").read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != \
            "e7867aadeefe61af95fc46571c69d587199f6db37bb298c80e98cc0923eb0ab2":
        raise ValueError("unexpected frozen T5 manifest identity")
    manifest = json.loads(manifest_bytes)
    if (manifest.get("schema_version") != 1 or
            manifest.get("profile_id") != "navigator-xc7z020-w8-16x16-k64-apanel-v1" or
            manifest.get("layout_version") != 3 or manifest.get("deployable") is not False or
            manifest.get("hardware_validation") != "NOT_RUN" or
            manifest.get("state") != "REFERENCE_READY" or
            manifest.get("tx_bytes") != 1278336 or manifest.get("rx_bytes") != 49152):
        raise ValueError("unexpected T5 reference bundle identity")
    if manifest.get("source_w8_bundle", {}).get("sha256") != \
            "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde":
        raise ValueError("unexpected T5 source candidate identity")
    table_path = root / "work_table.json"
    if hashlib.sha256(table_path.read_bytes()).hexdigest() != manifest.get("work_table_sha256"):
        raise ValueError("T5 work table identity mismatch")
    for relative, entry in manifest.get("generated_files", {}).items():
        path = root / relative
        if (not path.is_file() or path.stat().st_size != entry.get("bytes") or
                hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("sha256")):
            raise ValueError("T5 generated file identity mismatch: " + relative)
    required = {
        "out": ("p1", 2432, 1011904,
                "935fbd406ef993f29ecdce89ce03bb647729c72545170b401942358507dc08eb"),
        "ffn3": ("p2", 640, 266432,
                 "508a120bb11d391d30a38849b7aa637bd09511d76747417a29b8cac0b17c7aa4"),
    }
    total_tx = total_rx = total_fills = 0
    for name, (source, expected_k, expected_tx, expected_schedule_hash) in required.items():
        relative = source + "/schedule.json"
        entry = manifest.get("generated_files", {}).get(relative)
        path = root / relative
        if (not entry or entry.get("sha256") != expected_schedule_hash or
                not path.is_file() or path.stat().st_size != entry.get("bytes") or
                hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("sha256")):
            raise ValueError("T5 schedule identity mismatch: " + relative)
        schedule = json.loads(path.read_text(encoding="utf-8"))
        if (schedule.get("layout_version") != 3 or
                schedule.get("gemm") != {"m": 32, "k": expected_k, "n": 192} or
                schedule.get("tile") != {"m": 16, "k": 64, "n": 16} or
                len(schedule.get("works", [])) != 24):
            raise ValueError("T5 schedule dimensions mismatch: " + relative)
        tx = 0
        for index, work in enumerate(schedule["works"]):
            expected_cache = 1 if index % 12 == 0 else 2
            if (work.get("work_id") != index or work.get("cache_cmd") != expected_cache or
                    work.get("job_last") != (index == 23) or
                    work.get("m0") != (index // 12) * 16 or
                    work.get("n0") != (index % 12) * 16 or
                    work.get("m_valid") != 16 or work.get("n_valid") != 16 or
                    work.get("output_bytes") != 1024):
                raise ValueError("T5 fixed work row mismatch: " + relative)
            segments = work.get("segments", [])
            if (not segments or segments[0].get("role") != "PARAM" or
                    segments[0].get("byte_offset") != 0 or
                    segments[0].get("storage_bytes") != 8 or
                    segments[0].get("payload_bytes") != 1):
                raise ValueError("T5 PARAM layout mismatch: " + relative)
            expected_offset = 8
            roles = []
            for segment in segments[1:]:
                role = segment.get("role")
                if role not in ("A", "B") or segment.get("byte_offset") != expected_offset:
                    raise ValueError("T5 segment packing is not contiguous: " + relative)
                if segment.get("storage_bytes") != segment.get("payload_bytes"):
                    raise ValueError("T5 segment contains unsupported padding: " + relative)
                dims = segment.get("valid_dims", [])
                kval = dims[1] if role == "A" and len(dims) == 2 else (
                    dims[0] if role == "B" and len(dims) == 2 else 0)
                if (segment.get("physical_dims") != ([16, 64] if role == "A" else [64, 16]) or
                        not kval or segment.get("payload_bytes") != 16 * kval or
                        segment.get("slice_id") != len([r for r in roles if r == "B"])):
                    raise ValueError("T5 operand segment shape mismatch: " + relative)
                roles.append(role)
                expected_offset += segment["payload_bytes"]
            if (expected_offset != work["input_bytes"] or
                    ("A" in roles) != (expected_cache == 1) or
                    (expected_cache == 1 and roles.count("A") != roles.count("B")) or
                    not roles.count("B")):
                raise ValueError("T5 work input length or cache phase mismatch: " + relative)
            tx += work["input_bytes"]
            total_rx += work["output_bytes"]
            total_fills += expected_cache == 1
        if tx != expected_tx:
            raise ValueError("T5 effective TX total mismatch: " + relative)
        total_tx += tx
    if (total_tx, total_rx, total_fills) != (1278336, 49152, 4):
        raise ValueError("T5 projection totals mismatch")
    return manifest


def render_t5(root, manifest):
    lines = ["// Generated from the validated frozen T5 bundle; do not edit.",
             "// Manifest SHA-256: " + hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
             "// Work table SHA-256: " + manifest["work_table_sha256"]]
    for name, source in (("out", "p1"), ("ffn3", "p2")):
        schedule_path = source + "/schedule.json"
        schedule = json.loads((root / schedule_path).read_text(encoding="utf-8"))
        dims, tile = schedule["gemm"], schedule["tile"]
        works = schedule["works"]
        lines.append("static const Phase %s_phases[] = {" % name)
        phases = []
        work_phase_ranges = []
        tx_offset = 0
        for work in works:
            first = len(phases)
            for segment in work["segments"][1:]:
                role = segment["role"]
                kv = segment["valid_dims"][1 if role == "A" else 0]
                phases.append((role == "A", segment["k0"], kv,
                               segment["byte_offset"], segment["payload_bytes"]))
            work_phase_ranges.append((first, len(phases) - first, tx_offset))
            tx_offset += work["input_bytes"]
        for is_a, k0, kv, offset, payload in phases:
            lines.append("    {%s, %d, %d, %d, %d}," %
                         ("true" if is_a else "false", k0, kv, offset, payload))
        lines.append("};")
        lines.append("static const WorkPhases %s_work_phases[] = {" % name)
        for phase_first, phase_count, _ in work_phase_ranges:
            lines.append("    {%d, %d}," % (phase_first, phase_count))
        lines.append("};")
        lines.append("static const Work %s_works[] = {" % name)
        for work, (_, _, compact_offset) in zip(works, work_phase_ranges):
            lines.append("    {%d, %d, %d, %d, %d, %d, %d}," % (
                compact_offset, work["input_bytes"], work["output_bytes"],
                work["m0"], work["n0"], work["m_valid"], work["n_valid"]))
        lines.append("};")
        schedule_hash = manifest["generated_files"][schedule_path]["sha256"]
        lines.append('static const Profile %s_profile = {%d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %s_works, sizeof(%s_works)/sizeof(%s_works[0]), %s_phases, sizeof(%s_phases)/sizeof(%s_phases[0]), "%s", %s_work_phases, true};' % (
            name, dims["m"], dims["k"], dims["n"], dims["m"] * dims["k"], dims["k"] * dims["n"],
            tile["k"], tile["n"], works[0]["segments"][0]["fields"][0]["byte_offset"],
            tx_offset, schedule["staging"]["rx_bytes"],
            schedule["staging"]["logical_output_bytes"],
            name, name, name, name, name, name, schedule_hash, name))
    return "\n".join(lines) + "\n"


def render_t5_adapter(root, manifest):
    """Emit M4 node/shape/weight/table identities from validated T5 packets."""
    config = json.loads((ROOT / "configs/model_preparation/fixed_projection_reference.json").read_text(encoding="utf-8"))
    by_node = {item["node"]: item for item in config["blocks"]}
    lines = ["// Generated from the T5 profile and fixed M3 model configuration.",
             "static const OpShape kOpShapes[] = {"]
    for projection, name, source in (("out", "/out/MatMul_quant", "p1"),
                                     ("ffn3", "/feed_forward3/out_proj/MatMul_quant", "p2")):
        if name not in by_node:
            raise ValueError("fixed config lacks T5 node: " + name)
        schedule_path = source + "/schedule.json"
        schedule = json.loads((root / schedule_path).read_text(encoding="utf-8"))
        shape = by_node[name]
        a, b, y = shape["a_shape"], shape["b_shape"], shape["y_shape"]
        dims = schedule["gemm"]
        if (a[0] * a[1] != dims["m"] or a[2] != dims["k"] or
                b != [dims["k"], dims["n"]] or y != [a[0], a[1], dims["n"]]):
            raise ValueError("T5 schedule and fixed model shape differ: " + name)
        weight_sha = block_weight_sha256(root, source, schedule)
        schedule_sha = manifest["generated_files"][schedule_path]["sha256"]
        lines.append('    {hal::Projection::%s, "%s", "%s", "%s", true, {%s}, {%s}, {%s}},' % (
            projection, name, weight_sha, schedule_sha,
            ", ".join(map(str, a)), ", ".join(map(str, b)), ", ".join(map(str, y))))
    lines.extend(("};", ""))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, default=ROOT / "model/prepared/20261123-navigator-8x8-reference")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--kernel", action="store_true", help="Generate C tables for the kernel adapter")
    parser.add_argument("--codec", action="store_true", help="Generate validated host packet codec metadata")
    parser.add_argument("--adapter", action="store_true", help="Generate shape-to-projection mapping")
    parser.add_argument("--navigator-16x16", action="store_true",
                        help="Generate legacy dual-projection dispatch tables for the locked 16x16 candidate")
    parser.add_argument("--t5-panel-cache", action="store_true",
                        help="Generate opt-in variable-length T5 FILL/HIT tables from the frozen T5 bundle")
    parser.add_argument("--t5-adapter", action="store_true",
                        help="Emit M4 OpShape identities alongside T5 HAL tables")
    parser.add_argument("--shape-output", type=Path,
                        help="Destination for the M4 OpShape include when --t5-adapter is selected")
    args = parser.parse_args()
    if args.t5_panel_cache:
        if args.navigator_16x16 or any((args.kernel, args.codec, args.adapter)):
            parser.error("--t5-panel-cache generates only HAL projection tables")
        if args.t5_adapter and not args.shape_output:
            parser.error("--t5-adapter requires --shape-output")
        manifest = validate_t5_bundle(args.bundle)
        with args.output.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(render_t5(args.bundle, manifest))
        if args.t5_adapter:
            with args.shape_output.open("x", encoding="ascii", newline="\n") as stream:
                stream.write(render_t5_adapter(args.bundle, manifest))
        return
    if args.navigator_16x16:
        if any((args.kernel, args.codec, args.adapter)):
            parser.error("--navigator-16x16 emits only dual-projection HAL tables")
        reference = (args.bundle / "manifest.json").read_bytes()
        digest = hashlib.sha256(reference).hexdigest()
        if digest != "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde":
            raise ValueError("unexpected Navigator 16x16 candidate manifest")
        manifest = json.loads(reference)
        manifest["files"] = manifest["generated_files"]
        for source in ("p1", "p2"):
            name = source + "/schedule.json"
            schedule = (args.bundle / name).read_bytes()
            entry = manifest["files"][name]
            if len(schedule) != entry["bytes"] or hashlib.sha256(schedule).hexdigest() != entry["sha256"]:
                raise ValueError(f"{name} does not match the locked candidate")
        with args.output.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(render(args.bundle, manifest, {"p1": "out", "p2": "ffn3"}))
        return
    manifest = validate_bundle(args.bundle)
    if sum((args.kernel, args.codec, args.adapter)) > 1:
        parser.error("--kernel, --codec and --adapter are mutually exclusive")
    output = (render_kernel if args.kernel else render_codec if args.codec else
              render_adapter if args.adapter else render)(args.bundle, manifest)
    with args.output.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(output)


if __name__ == "__main__":
    main()
