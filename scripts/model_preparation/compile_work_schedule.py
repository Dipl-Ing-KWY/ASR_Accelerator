"""Compile address-free reference schedules from one validated profile."""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json"


def align(n, a):
    return ((n + a - 1) // a) * a


def load_profile(path=PROFILE):
    profile = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if (
        profile.get("schema_version") != 1
        or profile.get("profile_id") != "navigator-xc7z020-8x8-axi-simple-reference-v1"
        or profile.get("scope") != "offline_reference"
        or profile.get("deployable") is not False
        or profile.get("layout_version") != 1
    ):
        raise ValueError("unsupported reference profile identity")
    tile, transport = profile["tile"], profile["transport"]
    capacity, arithmetic, param = (
        profile["capacities"],
        profile["arithmetic"],
        profile["param"],
    )
    ints = [
        (tile, ("rows", "cols", "k", "max_total_k", "acc_bits")),
        (
            transport,
            (
                "axis_bytes",
                "btt_bits",
                "address_bits",
                "address_alignment_bytes",
                "packet_slot_alignment_bytes",
            ),
        ),
        (
            capacity,
            (
                "max_tx_packet_bytes",
                "max_rx_packet_bytes",
                "max_work_count_per_job",
                "staging_budget_bytes",
                "m7_slice_operand_bytes",
                "m7_output_tile_bytes",
            ),
        ),
    ]
    if any(
        type(group[key]) is not int or group[key] <= 0
        for group, keys in ints
        for key in keys
    ):
        raise ValueError("profile requires positive integer capacities")
    axis, addr_align, slot_align = (
        transport[x]
        for x in (
            "axis_bytes",
            "address_alignment_bytes",
            "packet_slot_alignment_bytes",
        )
    )
    if (
        transport["mode"] != "simple"
        or transport["dre"] is not False
        or transport["micro_dma"] is not False
        or addr_align != axis
        or slot_align % addr_align
        or axis & (axis - 1)
        or slot_align & (slot_align - 1)
        or transport["btt_bits"] > 32
        or transport["address_bits"] > 64
    ):
        raise ValueError("unsupported transport configuration")
    btt_max = (1 << transport["btt_bits"]) - 1
    if max(capacity["max_tx_packet_bytes"], capacity["max_rx_packet_bytes"]) > btt_max:
        raise ValueError("packet capacity exceeds BTT")
    if (
        arithmetic
        != {
            "a_dtype": "uint8",
            "b_dtype": "int8",
            "y_dtype": "int32",
            "b_zero_point": 0,
        }
        or tile["acc_bits"] != 32
        or tile["k"] > tile["max_total_k"]
    ):
        raise ValueError("unsupported arithmetic")
    field = param["fields"]
    if (
        len(field) != 1
        or param["payload_bytes"] != 1
        or field[0]
        != {
            "name": "za",
            "dtype": "uint8",
            "count": 1,
            "byte_offset": 0,
            "source": "runtime_tensor",
            "range": [0, 255],
        }
    ):
        raise ValueError("unsupported parameter encoding")
    if (
        tile["rows"] * tile["k"] + tile["k"] * tile["cols"]
        > capacity["m7_slice_operand_bytes"]
        or tile["rows"] * tile["cols"] * 4 > capacity["m7_output_tile_bytes"]
    ):
        raise ValueError("tile exceeds M7 storage")
    return profile


def compile_schedule(m, k, n, *, profile=None, staging_limit=None):
    profile = load_profile() if profile is None else profile
    tile, trans, caps = profile["tile"], profile["transport"], profile["capacities"]
    mt, kt, nt = tile["rows"], tile["k"], tile["cols"]
    axis, slot_align = trans["axis_bytes"], trans["packet_slot_alignment_bytes"]
    limit = caps["staging_budget_bytes"] if staging_limit is None else staging_limit
    if any(type(x) is not int or x <= 0 for x in (m, k, n, limit)):
        raise ValueError("positive integer dimensions and staging limit required")
    if k > tile["max_total_k"] or k * 255 * 128 > (1 << (tile["acc_bits"] - 1)) - 1:
        raise ValueError("K or accumulator capacity exceeded")
    if ((m + mt - 1) // mt) * ((n + nt - 1) // nt) > caps["max_work_count_per_job"]:
        raise ValueError("work capacity exceeded")
    works, slot = [], 0
    param = profile["param"]
    field = param["fields"][0]
    for m0 in range(0, m, mt):
        for n0 in range(0, n, nt):
            mv, nv = min(mt, m - m0), min(nt, n - n0)
            segs = [
                dict(
                    role="PARAM",
                    slice_id=None,
                    byte_offset=0,
                    payload_bytes=param["payload_bytes"],
                    storage_bytes=align(param["payload_bytes"], axis),
                    element_dtype=field["dtype"],
                    physical_dims=[field["count"]],
                    valid_dims=[field["count"]],
                    pad_rule="zero",
                    fields=[
                        dict(
                            name=field["name"],
                            dtype=field["dtype"],
                            count=field["count"],
                            byte_offset=field["byte_offset"],
                            source="runtime",
                            minimum=field["range"][0],
                            maximum=field["range"][1],
                        )
                    ],
                )
            ]
            off = segs[0]["storage_bytes"]
            for s, k0 in enumerate(range(0, k, kt)):
                kv = min(kt, k - k0)
                for role, dims, valid, pad in [
                    ("A", [mt, kt], [mv, kv], "za"),
                    ("B", [kt, nt], [kv, nv], "zero"),
                ]:
                    payload = math.prod(dims)
                    is_last = role == "B" and k0 + kv == k
                    span = payload if is_last else align(payload, axis)
                    segs.append(
                        dict(
                            role=role,
                            slice_id=s,
                            byte_offset=off,
                            payload_bytes=payload,
                            storage_bytes=span,
                            element_dtype="uint8" if role == "A" else "int8",
                            physical_dims=dims,
                            valid_dims=valid,
                            pad_rule=pad,
                            k0=k0,
                            first_k=s == 0,
                            last_k=k0 + kv == k,
                        )
                    )
                    off += span
            output = mv * nv * 4
            if (
                off > caps["max_tx_packet_bytes"]
                or output > caps["max_rx_packet_bytes"]
            ):
                raise ValueError("DMA packet capacity exceeded")
            slot_bytes = align(off, slot_align)
            works.append(
                dict(
                    work_id=len(works),
                    batch_instance=0,
                    m0=m0,
                    n0=n0,
                    m_valid=mv,
                    n_valid=nv,
                    slice_count=(k + kt - 1) // kt,
                    segments=segs,
                    input_bytes=off,
                    output_bytes=output,
                    tx_slot_offset=slot,
                    tx_slot_bytes=slot_bytes,
                    copy_plan=[
                        dict(src=r * nv * 4, dst=((m0 + r) * n + n0) * 4, length=nv * 4)
                        for r in range(mv)
                    ],
                    input_last_tkeep=(1 << ((off - 1) % axis + 1)) - 1,
                    output_last_tkeep=(1 << ((output - 1) % axis + 1)) - 1,
                )
            )
            slot += slot_bytes
    rx = align(max(w["output_bytes"] for w in works), slot_align)
    logical = align(m * n * 4, slot_align)
    total = slot + rx + logical
    if total > limit or total > 1 << trans["address_bits"]:
        raise ValueError("single-job staging capacity exceeded")
    return dict(
        schema_version=1,
        gemm=dict(m=m, k=k, n=n),
        tile=dict(m=mt, k=kt, n=nt),
        axis_bytes=axis,
        slot_alignment=slot_align,
        works=works,
        staging=dict(
            tx_bytes=slot,
            rx_bytes=rx,
            logical_output_bytes=logical,
            total_bytes=total,
            ceiling_bytes=limit,
        ),
        operand_slice_bytes=mt * kt + kt * nt,
        output_tile_max_bytes=mt * nt * 4,
    )
