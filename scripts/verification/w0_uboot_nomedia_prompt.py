"""Read the pinned U-Boot console evidence from the verified export."""

import re
import struct

from validate_w0_pool_dt import parse_fdt
from verify_uboot_review_archive import VerificationError


SUBCOMMANDS = {
    "cmd_bootm_sub": ("start", "loados", "ramdisk", "fdt", "cmdline", "bdt", "prep", "fake", "go"),
    "cmd_clk_sub": ("dump", "setfreq"),
    "cmd_env_sub": ("default", "delete", "edit", "export", "grep", "import", "print", "run", "set", "exists"),
}


def inspect_prompt(artifacts, elf):
    """Derive linked and DT facts without evaluating commands or running code."""
    blob = artifacts["u-boot"]
    segment = elf["load_segment"]
    symbols = elf["symbols"]

    def offset(address, size):
        relative = address - segment["vaddr"]
        if relative < 0 or relative + size > segment["filesz"]:
            raise VerificationError("prompt data outside file-backed ELF load span")
        return segment["offset"] + relative

    def string(address):
        start = offset(address, 1)
        end = blob.find(b"\0", start, segment["offset"] + segment["filesz"])
        if end < 0:
            raise VerificationError("unterminated prompt string")
        return blob[start:end].decode("ascii")

    # Read the ELF's actual object sizes. Each cmd_tbl in this ARM build is
    # seven 32-bit words. Its first word points to the registered command name.
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", blob)
    sections = [struct.unpack_from("<10I", blob, header[6] + 40 * i)
                for i in range(header[12])]
    sizes = {}
    for section in sections:
        if section[1] != 2:
            continue
        strings = sections[section[6]]
        for at in range(section[4], section[4] + section[5], 16):
            name, addr, size, *_ = struct.unpack_from("<IIIBBH", blob, at)
            begin = strings[4] + name
            end = blob.find(b"\0", begin, strings[4] + strings[5])
            if end >= 0:
                sizes[(blob[begin:end], addr)] = size

    tables = {}
    for table, expected in SUBCOMMANDS.items():
        addr = symbols[table]
        size = sizes[table.encode("ascii"), addr]
        if size != 28 * len(expected):
            raise VerificationError(f"unexpected linked table size for {table}")
        at = offset(addr, size)
        names = tuple(string(struct.unpack_from("<I", blob, at + i)[0])
                      for i in range(0, size, 28))
        if names != expected:
            raise VerificationError(f"unexpected linked registrations for {table}")
        tables[table] = names

    addr = symbols["default_environment"]
    size = sizes[b"default_environment", addr]
    at = offset(addr, size)
    env = dict(item.decode("ascii").split("=", 1)
               for item in blob[at:at + size].split(b"\0") if item)
    if env.get("bootdelay") != "-1" or {"bootcmd", "preboot", "fdtcontroladdr"} & env.keys():
        raise VerificationError("default environment disagrees with scoped manual prompt")

    control, reserves = parse_fdt(artifacts["control.dtb"])
    nodes = {child.name: child for child in control.children}
    if "config" in nodes:
        raise VerificationError("unexpected control FDT /config node")
    stdout = nodes["chosen"].props.get("stdout-path")
    serial0 = nodes["aliases"].props.get("serial0")
    if stdout != b"serial0:115200n8\0" or serial0 != b"/axi/serial@e0000000\0":
        raise VerificationError("unexpected control FDT console selection")
    axi = {child.name: child for child in nodes["axi"].children}
    buses = {name: axi[name].props.get("status")
             for name in ("i2c@e0004000", "i2c@e0005000")}
    if set(buses.values()) != {b"disabled\0"}:
        raise VerificationError("unexpected control FDT I2C status")

    disassembly = artifacts["linked-disassembly.txt"].decode("utf-8")
    calls = {}
    for fn, targets in {
        "fdtdec_setup": ("env_get_hex", "fdtdec_prepare_fdt", "fdtdec_board_setup"),
        "run_main_loop": ("main_loop",),
        "main_loop": ("cli_init", "bootdelay_process", "cli_process_fdt",
                      "cli_secure_boot_cmd", "autoboot_command", "cli_loop"),
    }.items():
        block = re.search(rf"(?m)^[0-9a-f]+ <{fn}>:\n((?:[^\n]+\n)+)", disassembly)
        if block is None:
            raise VerificationError(f"missing linked function {fn}")
        actual = re.findall(r"\bb(?:l|lx)?\s+\w+ <(\w+)>", block[1])
        if [target for target in actual if target in targets] != list(targets):
            raise VerificationError(f"unexpected linked call sequence in {fn}")
        calls[fn] = targets

    # Verify the exact candidate's ARM literal-pool words used by the two
    # linked routines. Both the word and the target are read from the ELF.
    def literal(address):
        return struct.unpack_from("<I", blob, offset(address, 4))[0]

    if (literal(symbols["fdtdec_setup"] + 0x4c) != symbols["_end"]
            or string(literal(symbols["fdtdec_setup"] + 0x50)) != "fdtcontroladdr"
            or string(literal(symbols["cli_process_fdt"] + 0x30)) != "bootcmd"
            or string(literal(symbols["cli_process_fdt"] + 0x34)) != "bootsecure"):
        raise VerificationError("unexpected linked control FDT or CLI override literals")

    return {
        "subcommands": tables,
        "linked_calls": calls,
        "control_dtb_linked_origin": symbols["_end"],
        "control_dtb_i2c_status": dict.fromkeys(buses, "disabled"),
        "control_dtb_reservation_entries_half_open": reserves,
        "control_dtb_stdout_path": stdout[:-1].decode("ascii"),
        "control_dtb_config_present": False,
        "default_bootdelay": env["bootdelay"],
        "default_environment_keys": sorted(env),
        "prompt_witnessed": False,
    }
