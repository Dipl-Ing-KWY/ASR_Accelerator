#!/usr/bin/env python3
"""Inventory DT references to Zynq FCLK0. Success does not authorize clock changes."""
import subprocess
import sys

dtb, = sys.argv[1:]


def fdt(option, node, *args):
    return subprocess.check_output(["fdtget", *option, dtb, node, *args], text=True).strip()


def cells(node, key):
    return list(map(int, fdt(["-t", "u"], node, key).split()))


def walk(node, enabled):
    props = set(fdt(["-p"], node).splitlines())
    enabled &= "status" not in props or fdt([], node, "status") in ("ok", "okay")
    yield node, props, enabled
    for child in fdt(["-l"], node).splitlines():
        yield from walk(node.rstrip("/") + "/" + child, enabled)


nodes = list(walk("/", True))
providers = {}
target = []
for node, props, enabled in nodes:
    if "#clock-cells" not in props:
        continue
    if "phandle" not in props:
        continue
    phandle, = cells(node, "phandle")
    width, = cells(node, "#clock-cells")
    if not phandle or phandle in providers:
        sys.exit("invalid or duplicate clock provider phandle")
    providers[phandle] = width
    if enabled and "compatible" in props and "xlnx,ps7-clkc" in fdt([], node, "compatible").split():
        if width != 1:
            sys.exit("unexpected Zynq clock specifier")
        target.append(phandle)
if len(target) != 1:
    sys.exit("expected one active Zynq clkc")
conflicts = []
for node, props, enabled in nodes:
    if not enabled:
        continue
    for key in ("clocks", "assigned-clocks", "assigned-clock-parents"):
        if key not in props:
            continue
        words = cells(node, key)
        while words:
            handle = words.pop(0)
            if not handle and key.startswith("assigned-"):
                continue
            width = providers.get(handle)
            if width is None or len(words) < width:
                sys.exit(f"unresolved {node} {key}")
            if handle == target[0] and words[:width] == [15]:
                conflicts.append(f"{node} {key}")
            del words[:width]
if conflicts:
    sys.exit("FCLK0 reference(s): " + ", ".join(conflicts))
print("DT contains no enabled standard FCLK0 references; non-DT and concurrent consumers remain unresolved")
