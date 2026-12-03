"""Extract direct A32 branch and literal-pool evidence from the pinned kernel ELF."""

import bisect
import re
import struct

from elf_load_evidence import checked_slice, parse_elf


STARTUP = (
    "do_populate_rootfs", "kernel_init_freeable", "console_on_rootfs", "kernel_init",
    "run_init_process", "try_to_run_init_process", "prepare_namespace", "initrd_load",
    "clean_path", "do_name", "do_copy",
    "early_init_dt_scan_chosen", "init_setup", "rdinit_setup", "setup_arch",
    "zynq_init_machine", "zynq_init_late", "zynq_irq_init", "zynq_timer_init",
    "zynq_memory_init", "zynq_early_slcr_init", "zynq_early_efuse_init",
    "zynq_pm_late_init", "zynq_cpuidle_probe", "zynq_enter_idle", "zynq_clk_setup",
    "zynq_efuse_cpu_state", "zynq_slcr_cpu_start", "of_find_compatible_node",
    "cdns_wdt_probe", "cdns_wdt_stop", "w0_static_audit", "w0_static_clock_audit",
    "of_platform_device_create_pdata", "of_platform_bus_create", "asr_w0_capture_clock",
)
WORD_WINDOWS = {
    "do_populate_rootfs": (0x08, 0x98),
    "do_name": (0x98, 0x138),
    "kernel_init_freeable": (0x150, 0x1e4),
    "kernel_init": (0x50, 0xf0),
    "early_init_dt_scan_chosen": (0x174, 0x1c4),
    "zynq_init_machine": (0, 0x160),
    "zynq_pm_late_init": (0x04, 0x78),
    "zynq_enter_idle": (0, 0x100),
    "zynq_early_efuse_init": (0x04, 0x68),
    "zynq_efuse_cpu_state": (0, 0x50),
    "zynq_early_slcr_init": (0x70, 0xb4),
}


def inspect_startup_elf(elf, map_text):
    """Report linked instruction references without assuming branch reachability."""
    header = parse_elf(elf, "vmlinux")
    _, _, _, _, _, shoff, _, _, _, _, shentsize, shnum, _ = struct.unpack_from(
        "<HHIIIIIHHHHHH", elf, 16
    )
    sections = [struct.unpack("<10I", checked_slice(elf, shoff + i * shentsize, 40,
                                                  "section header")) for i in range(shnum)]
    symbols = {}
    mappings = {}
    for section in sections:
        _, kind, _, _, offset, size, link, _, _, stride = section
        if kind != 2:
            continue
        if stride != 16 or size % stride or link >= len(sections):
            raise ValueError("invalid vmlinux symbol table")
        strings = checked_slice(elf, sections[link][4], sections[link][5], "strings")
        table = checked_slice(elf, offset, size, "symbols")
        for name, addr, extent, info, _, index in struct.iter_unpack("<IIIBBH", table):
            end = strings.find(b"\0", name)
            if not index or end < 0:
                continue
            text = strings[name:end].decode("ascii", errors="replace")
            if re.fullmatch(r"\$[adt](?:\..*)?", text):
                mappings.setdefault(index, {})[addr] = text[1]
            if info & 0xf == 2 and extent:
                symbols.setdefault(text, (addr, extent, index))

    by_address = {}
    map_names = {}
    for line in map_text.splitlines():
        if match := re.fullmatch(r"([0-9a-f]{8})\s+[A-Za-z]\s+(\S+)", line):
            addr, name = match.groups()
            by_address.setdefault(int(addr, 16), []).append(name)
            map_names[name] = int(addr, 16)

    segments = header["load_segments"]

    def location(addr, size):
        for segment in segments:
            base = segment["linked_virtual_half_open"][0]
            if 0 <= addr - base <= segment["file_size"] - size:
                return segment["file_offset"] + addr - base
        return None

    def word(addr):
        offset = location(addr, 4)
        if offset is None:
            raise ValueError(f"linked word outside file PT_LOAD: {addr:#x}")
        return struct.unpack_from("<I", elf, offset)[0]

    def string(addr):
        offset = location(addr, 1)
        if offset is None:
            return None
        end = elf.find(b"\0", offset, offset + 160)
        if end == -1:
            return None
        text = elf[offset:end]
        if len(text) > 2 and all(c == 10 or 32 <= c <= 126 for c in text):
            return text.decode("ascii")
        return None

    found = {}
    for name in STARTUP:
        if name not in symbols:
            raise ValueError(f"required audit ELF function missing: {name}")
        start, size, index = symbols[name]
        if map_names.get(name) != start or start % 4:
            raise ValueError(f"map/ELF A32 entry mismatch: {name}")
        marks = sorted(mappings.get(index, {}).items())
        addresses = [addr for addr, _ in marks]
        entry_mark = bisect.bisect_right(addresses, start) - 1
        if entry_mark < 0 or marks[entry_mark][1] != "a":
            raise ValueError(f"unmapped A32 entry: {name}")
        calls = []
        literals = []
        words = {}
        low, high = WORD_WINDOWS.get(name, (0, 0))
        for pc in range(start, start + size - 3, 4):
            mark = bisect.bisect_right(addresses, pc) - 1
            if mark < 0 or marks[mark][1] != "a":
                continue
            insn = word(pc)
            if low <= pc - start < high:
                words[hex(pc)] = f"{insn:08x}"
            cond = insn >> 28
            # A32 B/BL only. Excludes BLX and literal-data mapping ranges.
            if cond != 15 and insn & 0x0e000000 == 0x0a000000:
                imm = insn & 0xffffff
                dest = (pc + 8 + ((imm ^ 0x800000) - 0x800000) * 4) & 0xffffffff
                if names := by_address.get(dest):
                    calls.append({"pc": hex(pc), "condition": cond, "targets": names,
                                  "link": bool(insn & 0x01000000)})
            if cond != 15 and insn & 0x0f7f0000 == 0x051f0000:
                imm = insn & 0xfff
                pool = pc + 8 + (imm if insn & 0x00800000 else -imm)
                val = word(pool)
                item = {"pc": hex(pc), "value": hex(val)}
                if names := by_address.get(val):
                    item["symbols"] = names
                if text := string(val):
                    item["string"] = text
                literals.append(item)
        found[name] = {"entry": hex(start), "bytes": size, "direct_branches": calls,
                       "ldr_pc_literals": literals}
        if words:
            found[name]["reviewed_a32_words"] = words
    return found
