#!/usr/bin/env python3
"""Review the input-tree policy for the inert W0 RAM maintenance proposal."""

import argparse
import json
from pathlib import Path

from validate_w0_pool_dt import parse_fdt
from w0_boot_worksheet import verified_bytes


REFERENCE_SHA256 = "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"
CHOSEN = {
    "stdout-path": b"serial0:115200n8\0",
    "bootargs": b"console=ttyPS0,115200 earlycon rdinit=/init ip=off\0",
}
ESSENTIAL = {
    "/", "/axi", "/cpus/cpu@0", "/cpus/cpu@1", "/fixedregulator",
    "/axi/interrupt-controller@f8f01000", "/axi/cache-controller@f8f02000",
    "/axi/serial@e0000000", "/axi/slcr@f8000000", "/axi/slcr@f8000000/clkc@100",
    "/axi/slcr@f8000000/rstc@200", "/axi/slcr@f8000000/pinctrl@700",
    "/axi/timer@f8f00200", "/axi/timer@f8001000", "/axi/timer@f8002000",
    "/axi/timer@f8f00600",
}
REQUIRED_DISABLED = {
    "/matrix@43c40000", "/axi/mmc@e0100000", "/axi/mmc@e0101000",
    "/axi/dma-controller@f8003000", "/axi/ethernet@e000b000",
    "/axi/ethernet@e000c000",
}


def _inventory(root):
    nodes = {}

    def walk(node):
        if node.path in nodes:
            raise ValueError(f"duplicate DT node {node.path}")
        nodes[node.path] = node.props
        for child in node.children:
            walk(child)

    walk(root)
    return nodes


def _reference_inventory(reference):
    nodes = _inventory(reference)
    required = ESSENTIAL | REQUIRED_DISABLED | {"/aliases", "/chosen", "/memory@0"}
    if missing := sorted(required - nodes.keys()):
        raise ValueError(f"reference lacks required paths: {missing}")
    if any(path == "/reserved-memory" or path.startswith("/reserved-memory/")
           for path in nodes):
        raise ValueError("unreviewed reserved-memory input")
    for path in ESSENTIAL | REQUIRED_DISABLED:
        if "compatible" not in nodes[path]:
            raise ValueError(f"reference lacks device identity at {path}")
    for path in ESSENTIAL:
        if nodes[path].get("status") not in (None, b"okay\0", b"ok\0"):
            raise ValueError(f"essential reference device unavailable at {path}")
    return nodes


def review_policy(reference, candidate, memreserve):
    """Check a parsed proposal against a trusted reference and empty input reservations."""
    expected_nodes = _reference_inventory(reference)
    actual_nodes = _inventory(candidate)
    if actual_nodes.keys() != expected_nodes.keys():
        extra = sorted(actual_nodes.keys() - expected_nodes.keys())
        missing = sorted(expected_nodes.keys() - actual_nodes.keys())
        raise ValueError(f"unknown or missing DT paths: extra={extra}, missing={missing}")
    if memreserve:
        raise ValueError("unreviewed or inherited input FDT memory reservation")
    for path, props in expected_nodes.items():
        expected = dict(props)
        if path == "/chosen":
            expected = CHOSEN
        elif path not in ESSENTIAL and "compatible" in props:
            expected["status"] = b"disabled\0"
        actual = actual_nodes[path]
        if actual != expected:
            changed = sorted(name for name in actual.keys() | expected.keys()
                             if actual.get(name) != expected.get(name))
            raise ValueError(f"unexpected DT properties at {path}: {changed}")


def inspect_reference(path):
    """Check the pinned input and report proposed edits without emitting a tree."""
    root, reserved = parse_fdt(verified_bytes(path, REFERENCE_SHA256))
    nodes = _reference_inventory(root)
    if reserved != [(0x2f12c000, 0x2ffff514)]:
        raise ValueError("unexpected historical FDT header reservation")
    return {
        "reference_sha256": REFERENCE_SHA256,
        "status": "REVIEW_PROPOSAL_ONLY",
        "preserved_essential_paths": sorted(ESSENTIAL),
        "newly_disabled_paths": sorted(
            name for name, props in nodes.items()
            if name not in ESSENTIAL and "compatible" in props
            and props.get("status") != b"disabled\0"
        ),
        "proposed_chosen": {key: value[:-1].decode("ascii") for key, value in CHOSEN.items()},
        "historical_memreserve_removed_from_proposal": reserved,
        "selected_input_dtb": None,
        "selected_effective_dtb": None,
        "boot_qualified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("historical_reference", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect_reference(args.historical_reference), indent=2, sort_keys=True))
    except (OSError, ValueError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
