#!/usr/bin/env python3
"""Compare two saved Zynq ARM links and report what changed at SMP call sites."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from elf_load_evidence import parse_elf, sha256
from stage_w0_resource_review import parse_fdt, _inventory


FUNCTIONS = (
    "secondary_startup", "__secondary_switched", "__enable_mmu", "__v7_setup",
    "zynq_smp_prepare_cpus", "scu_enable", "zynq_efuse_cpu_state",
    "zynq_boot_secondary", "zynq_cpun_start", "zynq_secondary_trampoline",
    "zynq_slcr_cpu_stop", "zynq_slcr_cpu_start", "zynq_slcr_cpu_state_read",
    "zynq_slcr_cpu_state_write", "__cpu_up", "secondary_start_kernel",
    "wait_for_completion_timeout", "__memcpy", "__memset", "_set_bit", "_printk",
    "__stack_chk_fail", "smp_init", "kernel_init_freeable", "w0_boot_init",
)
INSN = re.compile(r"^\s*([\da-f]+):\s+([\da-f]{8})\s+(.*)$", re.M)
BRANCH = re.compile(r"^b[a-z]*\s+[\da-f]+\s+<([^>]+)>$")
WORD = re.compile(r"^\.word\s+0x[\da-f]+$")


class Link:
    def __init__(self, path, objdump):
        self.path = path
        self.objdump = objdump
        self.data = path.read_bytes()
        self.segments = parse_elf(self.data, path.name)["load_segments"]
        self.symbols = {}
        for row in (path.parent / "System.map").read_text(encoding="ascii").splitlines():
            address, _, name = row.split()
            self.symbols.setdefault(int(address, 16), set()).add(name)

    def words(self, function):
        output = subprocess.check_output([self.objdump, "-dw", f"--disassemble={function}", str(self.path)],
                                         text=True)
        words = [(int(address, 16), int(word, 16), opcode) for address, word, opcode in INSN.findall(output)]
        if not words:
            raise ValueError(f"{function} not disassembled")
        return words

    def cstring(self, address, *, allow_empty=False):
        for seg in self.segments:
            base = seg["linked_virtual_half_open"][0]
            offset = address - base
            if 0 <= offset < seg["file_size"]:
                start = seg["file_offset"] + offset
                end = start + min(160, seg["file_size"] - offset)
                data, nul, _ = self.data[start:end].partition(b"\0")
                if nul and (data or allow_empty) and all(c in (1, 9, 10, 13) or 32 <= c < 127 for c in data):
                    return data.decode("ascii")
        return None


def classify(a, b, old, new, *, allow_empty=False):
    from_branch, to_branch = BRANCH.fullmatch(old[2]), BRANCH.fullmatch(new[2])
    if from_branch and to_branch and from_branch[1] == to_branch[1] and old[2].split()[0] == new[2].split()[0]:
        return "same branch target", from_branch[1]
    if WORD.fullmatch(old[2]) and WORD.fullmatch(new[2]):
        common = a.symbols.get(old[1], set()) & b.symbols.get(new[1], set())
        if common:
            return "same named object address", sorted(common)
        value = a.cstring(old[1], allow_empty=allow_empty)
        if value is not None and value == b.cstring(new[1], allow_empty=allow_empty):
            return "same string address", value
    return "other word change", None


def compare(a, b, name):
    old, new = a.words(name), b.words(name)
    result = {"starts": [f"{old[0][0]:08x}", f"{new[0][0]:08x}"], "words": [len(old), len(new)]}
    if len(old) != len(new):
        return {**result, "status": "different disassembly length"}
    differences = []
    for before, after in zip(old, new):
        if before[0] - old[0][0] != after[0] - new[0][0]:
            raise ValueError(f"disassembly offset differs for {name}")
        if before[1] != after[1]:
            # This literal is the singular suffix in the SMP summary printk.
            allow_empty = name == "smp_init" and before[0] - old[0][0] == 0x64
            kind, target = classify(a, b, before, after, allow_empty=allow_empty)
            differences.append([f"{before[0]:08x}", f"{before[1]:08x}", f"{after[1]:08x}", kind, target])
    return {**result, "word_changes": differences}


def fdt_delta(old, new):
    def nodes(path):
        tree, reservations = parse_fdt(path.read_bytes())
        return _inventory(tree), reservations
    a, old_reservations = nodes(old)
    b, new_reservations = nodes(new)
    if a.keys() != b.keys() or old_reservations != new_reservations:
        raise ValueError("DT nodes or FDT header reservations changed")
    return [[path, prop, [tree[path].get(prop, b"").hex() for tree in (a, b)]]
            for path in a for prop in sorted(a[path].keys() | b[path].keys())
            if a[path].get(prop) != b[path].get(prop)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--objdump", required=True)
    for name in ("observer", "owner", "observer-fdt", "owner-fdt"):
        parser.add_argument(name.replace("-", "_"), type=Path)
    args = parser.parse_args()
    a, b = [Link(path, args.objdump) for path in (args.observer, args.owner)]
    print(json.dumps({"vmlinux_sha256": [sha256(link.data) for link in (a, b)],
                      "fdt_delta": fdt_delta(args.observer_fdt, args.owner_fdt),
                      "functions": {name: compare(a, b, name) for name in FUNCTIONS}}, indent=2))


if __name__ == "__main__":
    main()
