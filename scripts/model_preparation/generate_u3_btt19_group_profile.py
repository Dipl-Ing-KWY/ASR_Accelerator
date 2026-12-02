#!/usr/bin/env python3
"""Generate the isolated, non-deployable U3 BTT19 M6 and M7 group profile."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from string import Template

CONTRACT_SHA256 = "73641b4042d0d92febca550663d44b4c79880ac2abfd0938c5276d4d1c40eb8c"
U3_CONTROL_SHA256 = "48d05bb1b96ba2c5a489ca358626574c6113c20ac4328e1fd0cd56166e81d9ae"
T5_REFERENCE_SHA256 = "995a50ccd9e7f138eb268b1e379738f4f3cb7d162ce4744fec52448945323c4f"
T5_PROFILE_SHA256 = "efe11f82273251ddc655119cb45ee1a85db907f1c635a1b0960edfbd92c45a03"
T5_CACHE_ROM_SHA256 = "8f9ba1cc7ed118afa27d898ff0539a0ae7e55ca70bcea534b310fd805f02f4b9"
GROUPS = (
    (0x80000010, 1, 0, "p1", 0, 505952, 12288),
    (0x80000011, 1, 16, "p1", 12, 505952, 12288),
    (0x80000012, 2, 0, "p2", 0, 133216, 12288),
    (0x80000013, 2, 16, "p2", 12, 133216, 12288),
)
ABI = {"IP_ID": 0x4D365359, "ABI_VERSION": 0x80000004,
       "BUILD_ID": 0xF6060002, "CONFIG_ID": 0xF6060401}
BASE_REQUIRED = {
    "p1": (1, 1, 2432, 505952, 12288),
    "p2": (2, 1, 640, 133216, 12288),
}
BOARD_PROFILE = Path("configs/verification/navigator_m6_joint_probe.json")
BOARD_OVERLAY = Path("ps/driver/dts/navigator-u3-btt17-test.dtso.in")
FCLK_HZ = 100_000_000


def emit_platform_selection(out: Path, group_profile: dict, control_profile: dict,
                            contract_sha256: str, ledger_sha256: str) -> dict:
    """Emit candidate-only C/DT selection artifacts bound to this generated profile."""
    root = Path(__file__).resolve().parents[2]
    board_source = root / BOARD_PROFILE
    overlay_source = root / BOARD_OVERLAY
    board = json.loads(board_source.read_text(encoding="utf-8"))
    if board.get("deployable") is not False:
        raise ValueError("expected a test-only Navigator board profile")
    if control_profile.get("profile_id") != "navigator-u3-btt19-fixed-panel-v1" or \
            group_profile.get("profile_id") != control_profile.get("profile_id") or \
            group_profile.get("contract_sha256") != contract_sha256:
        raise ValueError("platform selection requires a matched generated BTT19 group profile")
    bases = {k.upper(): int(v, 0) for k, v in board["register_base"].items()}
    fclk = int(board["fclk_index"])
    spis = {k.upper(): int(v) for k, v in board["interrupt_spi"].items()}
    window = int(board["window_bytes"], 0)
    banner = ("Generated candidate; deployable=false. "
              f"profile={control_profile['profile_id']}; group_profile_sha256={sha(out / 'group_profile.json')}")
    h = ["/* " + banner + " */", "#ifndef ASR_BTT19_BOARD_GENERATED_H",
         "#define ASR_BTT19_BOARD_GENERATED_H", "#define ASR_BTT19_BOARD_GENERATED 1"]
    for name, value in [("DMA_BASE", bases["DMA"]), ("M6_BASE", bases["M6"]),
                        ("GPIO_BASE", bases["GPIO"]), ("WINDOW_BYTES", window),
                        ("FCLK_INDEX", fclk), ("FCLK_HZ", FCLK_HZ), ("MM2S_SPI", spis["MM2S"]),
                        ("S2MM_SPI", spis["S2MM"]), ("M6_SPI", spis["M6"]),
                        ("BTT_BITS", 19), ("DMA_DATA_WIDTH", 64),
                        ("DMA_ADDR_WIDTH", 32), ("DMA_HAS_DRE", 0),
                        ("USERID", 0xF6060400)]:
        h.append(f"#define ASR_BTT19_{name} 0x{value:08x}u")
    h.extend((f'#define ASR_BTT19_PROFILE_ID "{control_profile["profile_id"]}"',
              f'#define ASR_BTT19_CONTRACT_SHA256 "{contract_sha256}"',
              f'#define ASR_BTT19_GROUP_PROFILE_SHA256 "{sha(out / "group_profile.json")}"',
              f'#define ASR_BTT19_LEDGER_SHA256 "{ledger_sha256}"', "#endif", ""))
    board_header = out / "asr_btt19_board_generated.h"
    board_header.write_text("\n".join(h), encoding="ascii", newline="\n")

    template = Template(overlay_source.read_text(encoding="ascii"))
    dts_values = {"DMA_UNIT": f"{bases['DMA']:x}", "DMA_BASE": f"0x{bases['DMA']:08x}",
                  "WINDOW_BYTES": f"0x{window:08x}", "FCLK_INDEX": f"{fclk}",
                  "M6_BASE": f"0x{bases['M6']:08x}", "GPIO_BASE": f"0x{bases['GPIO']:08x}"}
    overlay = template.substitute(dts_values)
    old_btt = "xlnx,sg-length-width = <17>;"
    old_compat = "asr,navigator-u3-btt17-test-v1"
    if overlay.count(old_btt) != 1 or overlay.count(old_compat) != 1:
        raise ValueError("unexpected BTT17 overlay template")
    overlay = overlay.replace(
        old_btt,
        "xlnx,sg-length-width = <19>;\n"
        f"                assigned-clocks = <&clkc {fclk}>;\n"
        f"                assigned-clock-rates = <{FCLK_HZ}>;",
    ).replace(old_compat, "asr,navigator-u3-btt19-test-v1")
    dt = out / "navigator-u3-btt19-test.dtso"
    dt.write_text("/* " + banner + " */\n" + overlay, encoding="ascii", newline="\n")
    tcl_template = root / "scripts/build/build_navigator_u3_group_board_refine.tcl"
    tcl = out / "u3_btt19_platform_selection.tcl"
    tcl.write_text("\n".join(("# " + banner, f"set part {{{board['part']}}}",
                              f"set projection_profile_id {{{control_profile['profile_id']}}}",
                              f"set projection_contract_sha256 {{{contract_sha256}}}",
                              f"set projection_group_profile_sha256 {{{sha(out / 'group_profile.json')}}}",
                              "set projection_dt_compatible {asr,navigator-u3-btt19-test-v1}",
                              "set projection_btt_bits 19", "set projection_dma_mode Simple",
                              "set projection_dma_addr_width 32", "set projection_dma_data_width 64",
                              "set projection_dma_has_dre 0", "set projection_fclk_output FCLK0",
                              "set projection_fclk_owner Linux", f"set projection_fclk_expected_hz {FCLK_HZ}", "")),
                   encoding="ascii", newline="\n")
    return {"board_profile_sha256": sha(board_source), "dt_template_sha256": sha(overlay_source),
            "build_tcl_sha256": sha(tcl_template),
            "source_sha256": {
                "navigator_u3_btt19_group_trial.sv": sha(root / "pl/rtl/integration/navigator_u3_btt19_group_trial.sv"),
                "m7_u3_btt19_group_trial.sv": sha(root / "pl/rtl/dataflow/m7_u3_btt19_group_trial.sv"),
                "navigator_u3_btt19_group_board_top.sv": sha(root / "pl/rtl/integration/navigator_u3_btt19_group_board_top.sv"),
            },
            "generated": {p.name: sha(p) for p in (board_header, dt, tcl)}}


def emit_m5_header(groups: list, group_profile: dict, profile: dict, out: Path) -> None:
    lines = ["/* Generated by generate_u3_btt19_group_profile.py; do not edit. */",
             "#ifndef ASR_BTT19_GROUPS_GENERATED_H", "#define ASR_BTT19_GROUPS_GENERATED_H",
             "#include <linux/types.h>", "#define ASR_BTT19_GROUP_COUNT 4u",
             "#define ASR_BTT19_LEAF_COUNT 12u", "#define ASR_BTT19_MAX_GROUP_TX_BYTES 505952u",
             "#define ASR_BTT19_MAX_GROUP_RX_BYTES 12288u",
             f'#define ASR_BTT19_PROFILE_ID "{profile["profile_id"]}"',
             f'#define ASR_BTT19_CONTRACT_SHA256 "{group_profile["contract_sha256"]}"',
             f'#define ASR_BTT19_LEDGER_SHA256 "{group_profile["ledger_sha256"]}"',
             f'#define ASR_BTT19_GROUP_PROFILE_SHA256 "{sha(out / "group_profile.json")}"',
             "struct asr_btt19_group_record {", "    __u32 selector;", "    __u32 block_id;",
             "    __u32 shape_id;", "    __u32 tx_bytes;", "    __u32 rx_bytes;",
             "    __u32 job_tx_offset_bytes;", "    __u32 job_rx_offset_bytes;", "};",
             "static const struct asr_btt19_group_record asr_btt19_groups[ASR_BTT19_GROUP_COUNT] = {"]
    for g in groups:
        lines.append("    { 0x%08xu, %uu, %uu, %uu, %uu, %uu, %uu }," %
                     (g["selector"], g["block_id"], g["shape_id"], g["tx_bytes"],
                      g["rx_bytes"], g["job_tx_offset_bytes"], g["job_rx_offset_bytes"]))
    lines.extend(("};", "#endif", ""))
    (out / "asr_btt19_groups_generated.h").write_text("\n".join(lines), encoding="ascii", newline="\n")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8", newline="\n")


def run(argv):
    p = subprocess.run(argv, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"command failed ({p.returncode}): {' '.join(map(str, argv))}\n{p.stdout}{p.stderr}")
    return p.stdout + p.stderr


def validate_ledger(ledger):
    rows = ledger.get("candidate_btt19")
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("group ledger must have four BTT19 candidate rows")
    observed = [(r["node"], r["m0"], r["works"], r["tx_bytes"], r["rx_bytes"]) for r in rows]
    expected = [("p1", 0, 12, 505952, 12288), ("p1", 16, 12, 505952, 12288),
                ("p2", 0, 12, 133216, 12288), ("p2", 16, 12, 133216, 12288)]
    if observed != expected:
        raise ValueError(f"BTT19 ledger rows differ from the frozen contract: {observed}")


def emit_m7_package(groups, out: Path) -> None:
    lines = ["// Generated by generate_u3_btt19_group_profile.py; do not edit.",
             "package m7_u3_btt19_group_params_pkg;",
             "    localparam logic [31:0] BTT19_MAX_GROUP_TX_BYTES = 32'd505952;",
             "    localparam logic [31:0] BTT19_MAX_GROUP_RX_BYTES = 32'd12288;",
             "    localparam logic [31:0] BTT19_MAX_LEAF_TX_BYTES = 32'd77832;",
             "    localparam logic [31:0] BTT19_LEAF_RX_BYTES = 32'd1024;",
             "    localparam logic [3:0] BTT19_LEAF_COUNT = 4'd12;", "",
             "    function automatic logic [223:0] lookup_leaf(",
             "        input logic [31:0] selector, input logic [3:0] leaf_index",
             "    );", "        case ({selector, leaf_index})"]
    for group in groups:
        selector = group["selector"]
        for j, leaf in enumerate(group["leaves"]):
            fields = (f"32'd{leaf['work_id']}", f"32'd{leaf['m0']}", f"32'd{leaf['n0']}",
                      f"16'd{leaf['k_total']}", f"16'd{leaf['m_valid']}", f"16'd{leaf['n_valid']}",
                      f"2'd{leaf['cache_cmd']}", f"1'd{leaf['job_last']}",
                      f"32'd{leaf['expect_in_bytes']}", f"32'd{leaf['expect_out_bytes']}", "13'd0")
            lines += [f"            {{32'h{selector:08x}, 4'd{j}}}:",
                      f"                lookup_leaf = {{{', '.join(fields)}}};"]
    lines += ["            default: lookup_leaf = '0;", "        endcase", "    endfunction", "",
              "    function automatic logic group_valid(",
              "        input logic [31:0] block_id, shape_id, selector, tx_bytes, rx_bytes",
              "    );", "        case ({block_id, shape_id, selector})"]
    for group in groups:
        lines += [f"            {{32'd{group['block_id']}, 32'd1, 32'h{group['selector']:08x}}}:",
                  f"                group_valid = (tx_bytes == 32'd{group['tx_bytes']}) && (rx_bytes == 32'd{group['rx_bytes']});"]
    lines += ["            default: group_valid = 1'b0;", "        endcase", "    endfunction", "",
              "    function automatic logic group_panel_job_last(input logic [31:0] selector);",
              "        case (selector)",
              "            32'h80000011, 32'h80000013: group_panel_job_last = 1'b1;",
              "            default: group_panel_job_last = 1'b0;", "        endcase", "    endfunction", "endpackage", ""]
    (out / "m7_u3_btt19_group_params_pkg.sv").write_text("\n".join(lines), encoding="ascii", newline="\n")


def main():
    root = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contract", type=Path, default=root / "reports/P7-002/20261201-u3-int8/btt19-contract-draft.md")
    ap.add_argument("--ledger", type=Path, default=root / "reports/P7-002/20261201-u3-int8/raw/group-ledger.json")
    ap.add_argument("--t5-profile", type=Path, required=True)
    ap.add_argument("--u3-control-pkg", type=Path, required=True)
    ap.add_argument("--t5-reference-constants", type=Path, required=True)
    ap.add_argument("--v05-platform", action="store_true",
                    help="emit opt-in M5 group header and BTT19 candidate board/DT selection")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    if sha(args.contract) != CONTRACT_SHA256:
        raise SystemExit("BTT19 frozen contract SHA256 mismatch")
    if sha(args.u3_control_pkg) != U3_CONTROL_SHA256:
        raise SystemExit("BTT17 generated M6 package SHA256 mismatch")
    if sha(args.t5_reference_constants) != T5_REFERENCE_SHA256:
        raise SystemExit("T5 p1006 reference package SHA256 mismatch")
    if sha(args.t5_profile) != T5_PROFILE_SHA256:
        raise SystemExit("T5 control profile SHA256 mismatch")
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    validate_ledger(ledger)
    t5 = json.loads(args.t5_profile.read_text(encoding="utf-8"))
    if t5.get("deployable") is not False or t5.get("profile_id") != "navigator-xc7z020-w8-16x16-k64-apanel-v1":
        raise SystemExit("unexpected T5 source profile identity")
    source_works = t5.get("works", [])
    if len(source_works) != 48:
        raise SystemExit("T5 source profile must contain its 48 original work entries")
    args.out.mkdir(parents=True, exist_ok=False)

    profile = copy.deepcopy(t5)
    profile.update(profile_id="navigator-u3-btt19-fixed-panel-v1", task_id="P7-002",
                   status="Candidate", purpose="Isolated BTT19 fixed M-panel group trial",
                   normative_specification=f"BTT19 frozen group contract SHA256 {CONTRACT_SHA256}")
    profile["constants"].update(ABI, MAX_IN_PACKET_BYTES=505952, MAX_OUT_PACKET_BYTES=12288)
    for name, value in ABI.items():
        profile["registers"][name]["reset"] = value
    profile["works"] = []
    groups = []
    ledger_rows = ledger["candidate_btt19"]
    job_tx_offset = 0
    job_rx_offset = 0
    current_node = None
    for (selector, block, m0, node, first, tx_total, rx_total), lrow in zip(GROUPS, ledger_rows):
        if node != current_node:
            # Each node is one fixed-projection ioctl; its compact buffers start at byte zero.
            job_tx_offset = 0
            job_rx_offset = 0
            current_node = node
        if (lrow["node"], lrow["m0"], lrow["tx_bytes"], lrow["rx_bytes"]) != (node, m0, tx_total, rx_total):
            raise SystemExit(f"selector {selector:#x} ledger binding mismatch")
        node_id, shape_id, k_total, _, _ = BASE_REQUIRED[node]
        if block != node_id or lrow["works"] != 12:
            raise SystemExit(f"selector {selector:#x} block/leaf count mismatch")
        rows = [r for r in source_works if r["block_id"] == block and r["shape_id"] == shape_id
                and r["m0"] == m0 and r["work_id"] >= first and r["work_id"] < first + 12]
        rows.sort(key=lambda r: r["work_id"])
        if len(rows) != 12 or [r["work_id"] for r in rows] != list(range(first, first + 12)):
            raise SystemExit(f"T5 source schedule missing leaves for selector {selector:#x}")
        if sum(r["expect_in_bytes"] for r in rows) != tx_total or sum(r["expect_out_bytes"] for r in rows) != rx_total:
            raise SystemExit(f"T5 schedule totals mismatch for selector {selector:#x}")
        if any((r["k_total"], r["m_valid"], r["n_valid"], r["n0"]) != (k_total, 16, 16, j * 16)
               for j, r in enumerate(rows)):
            raise SystemExit(f"T5 leaf shape/order mismatch for selector {selector:#x}")
        profile["works"].append({
            "name": ("OUT_P1" if selector == 0x80000010 else "OUT_P2" if selector == 0x80000011
                     else "FFN3_P1" if selector == 0x80000012 else "FFN3_P2"),
            "block_id": block, "shape_id": shape_id, "work_id": selector,
            "expect_in_bytes": tx_total, "expect_out_bytes": rx_total,
            "m0": m0, "n0": 0, "m_valid": 16, "n_valid": 192, "k_total": k_total,
        })
        leaf_tx_offset = 0
        leaf_rx_offset = 0
        leaves = []
        for r in rows:
            leaf = {k: r[k] for k in ("work_id", "m0", "n0", "m_valid", "n_valid", "k_total",
                                      "cache_cmd", "job_last", "expect_in_bytes", "expect_out_bytes")}
            leaf["group_tx_offset_bytes"] = leaf_tx_offset
            leaf["group_rx_offset_bytes"] = leaf_rx_offset
            leaf_tx_offset += r["expect_in_bytes"]
            leaf_rx_offset += r["expect_out_bytes"]
            leaves.append(leaf)
        if (leaf_tx_offset, leaf_rx_offset) != (tx_total, rx_total):
            raise SystemExit(f"leaf offsets do not exactly cover selector {selector:#x}")
        groups.append({"selector": selector, "block_id": block, "shape_id": shape_id, "m0": m0,
                       "first_work_id": first, "k_total": k_total, "tx_bytes": tx_total,
                       "rx_bytes": rx_total, "job_tx_offset_bytes": job_tx_offset,
                       "job_rx_offset_bytes": job_rx_offset, "leaves": leaves})
        job_tx_offset += tx_total
        job_rx_offset += rx_total
    # Keep the published profile and generated table bound to the independent ledger.
    table_path = args.out / "group_profile.json"
    group_profile = {"schema_version": 1, "deployable": False,
                     "profile_id": profile["profile_id"], "contract_sha256": CONTRACT_SHA256,
                     "ledger_sha256": sha(args.ledger), "t5_profile_sha256": sha(args.t5_profile),
                     "u3_control_pkg_sha256": sha(args.u3_control_pkg),
                     "t5_reference_constants_sha256": sha(args.t5_reference_constants),
                     "selectors": groups}
    write_json(table_path, group_profile)
    profile["group_profile_sha256"] = sha(table_path)
    profile["projection_bundle_sha256"] = sha(table_path)
    control_path = args.out / "control_profile.json"
    write_json(control_path, profile)
    control_out = args.out / "control"
    run([sys.executable, str(root / "scripts/model_preparation/generate_m6_control_profile.py"),
         "--profile", str(control_path), "--output-dir", str(control_out)])
    emit_m7_package(groups, control_out)
    platform_files = {}
    if args.v05_platform:
        cache_rom_source = args.u3_control_pkg.with_name("m6_t5_cache_rom.sv")
        if not cache_rom_source.is_file():
            raise SystemExit(f"missing frozen T5 FILL/HIT cache ROM beside U3 package: {cache_rom_source}")
        if sha(cache_rom_source) != T5_CACHE_ROM_SHA256:
            raise SystemExit("frozen T5 FILL/HIT cache ROM SHA256 mismatch")
        cache_rom_out = control_out / cache_rom_source.name
        cache_rom_out.write_bytes(cache_rom_source.read_bytes())
        emit_m5_header(groups, group_profile, profile, args.out)
        platform_files = emit_platform_selection(args.out, group_profile, profile,
                                                 CONTRACT_SHA256, sha(args.ledger))
    manifest = {
        "deployable": False, "profile_id": profile["profile_id"],
        "contract_sha256": CONTRACT_SHA256, "ledger_sha256": sha(args.ledger),
        "t5_profile_sha256": sha(args.t5_profile), "control_profile_sha256": sha(control_path),
        "group_profile_sha256": sha(table_path), "u3_control_pkg_sha256": sha(args.u3_control_pkg),
        "t5_reference_constants_sha256": sha(args.t5_reference_constants),
        "generated": {name: sha(control_out / name) for name in
                      ("m6_control_params_pkg.sv", "asr_m6_control_generated.h", "m7_u3_btt19_group_params_pkg.sv")},
        "abi": ABI, "selectors": [g["selector"] for g in groups],
        "group_tx_bytes": [g["tx_bytes"] for g in groups],
        "group_rx_bytes": [g["rx_bytes"] for g in groups],
    }
    if args.v05_platform:
        manifest["platform_selection"] = platform_files
        manifest["generated"]["asr_btt19_groups_generated.h"] = sha(args.out / "asr_btt19_groups_generated.h")
        manifest["generated"]["m6_t5_cache_rom.sv"] = sha(control_out / "m6_t5_cache_rom.sv")
    write_json(args.out / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
