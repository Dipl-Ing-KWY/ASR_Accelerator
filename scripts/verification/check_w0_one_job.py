#!/usr/bin/env python3
"""Check a saved fixed-job console capture against separately reviewed owner facts."""

import argparse
from pathlib import Path
import re

from check_w0_resource_boot import once, smp_witness, review


READY = "ASR_W0_OWNER_READY "
CLOCK = "ASR_W0_OWNER_CLOCK nominal_hz=99999999 ccf_hz=99999999 id=4d4a5631 build=f6060002 config=f6064001 abi=1"
RETIRED = "ASR_W0_JOB_RETIRED "
PROMPT = "ASR_W0_ONE_AWAIT_CONFIRM type RUN W0 FFN3 ONCE"
GOLDEN = "PASS W0 FFN3 Linux job: 1 retired generation, 6144 exact INT32 words"
EXIT = "ASR_W0_ONE_CHILD_EXIT_0"


def ready(text, fdt, phys, dma):
    if not re.fullmatch(r"[0-9a-f]{64}", fdt) or any(
            address & 0x3ffff or not 0 < address <= 0xfffc0000 for address in (phys, dma)):
        raise ValueError("invalid independently reviewed FDT or aligned owner range")
    if any(marker in text for marker in ("ASR_W0_ONE_STOPPED", "FFN3 Linux job failed:")):
        raise ValueError("first-job failure in the original console capture")
    for token in (READY, "ASR_W0_OWNER_CLOCK ", PROMPT):
        if text.count(token) != 1:
            raise ValueError(f"missing or duplicate record: {token.strip()}")
    smp = smp_witness(text)
    owner = once(text, rf"^{READY}fdt={fdt} virq=(?P<virq>[1-9][0-9]*) hwirq=63 pool_phys={phys:x} "
                 rf"alloc=262144 dma_a={dma:x} dma_b={dma + 20480:x} dma_c={dma + 143360:x}$")
    prompt = once(text, rf"^{re.escape(PROMPT)}$")
    clock = once(text, rf"^{re.escape(CLOCK)}$\n")
    node = f"ffn3@{phys:x}"
    reservation_init = once(text, rf"^OF: reserved mem: initialized node {node}, compatible id shared-dma-pool$")
    reservation = once(text, rf"^OF: reserved mem: (?:0x)?0*{phys:x}\.\.(?:0x)?0*{phys + 0x3ffff:x} "
                       rf"\(256 KiB\) nomap non-reusable {node}$")
    cma = once(text, r"^cma: Reserved ([0-9]+) MiB at (?:0x)?([0-9a-f]+) on node (?:-1|[0-9]+)$")
    cma_start = int(cma[2], 16)
    entry = once(text, r"^Linux version [^\n]+$")
    init = once(text, r"^Run /init as init process$")
    if (re.search(r"OF: reserved mem:.*(?:OVERLAP DETECTED|failed to|unsupported node|invalid reg|compatible matching fail)", text)
            or not review.RAM[0] <= cma_start < cma_start + (int(cma[1]) << 20) <= phys
            or not entry.start() < cma.start() < reservation_init.start() < reservation.start()
            < clock.start() < owner.start() < init.start() < smp.start() < smp.end() <= prompt.start()):
        raise ValueError("clock, dedicated pool/CMA, owner or SMP boot order differs")
    if text[prompt.end():prompt.end() + 1] != "\n":
        raise ValueError("console prompt was not terminated")
    return prompt.end() + 1, int(owner["virq"])


def verify(text, fdt, phys, dma):
    boundary, _ = ready(text, fdt, phys, dma)
    for token in (RETIRED, GOLDEN, EXIT):
        if text.count(token) != 1:
            raise ValueError(f"missing or duplicate record: {token.strip()}")
    retired = once(text, rf"^{RETIRED}gen=1 node=2 status=2 error=0 rd=143360 wr=24576 "
                   r"rd_pending=0 wr_pending=0 irq_quiesced=1 cpu_acquired=1$")
    golden = once(text, rf"^{re.escape(GOLDEN)}$")
    exit_ok = once(text, rf"^{re.escape(EXIT)}$\n")
    if not boundary <= retired.start() < golden.start() < exit_ok.start():
        raise ValueError("owner, confirmation, retirement and Golden records are out of order")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--fdt-sha256", required=True)
    parser.add_argument("--pool-phys", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--dma-base", type=lambda value: int(value, 0), required=True)
    args = parser.parse_args()
    try:
        raw = args.capture.read_bytes()
        verify(raw.decode("utf-8").replace("\r\n", "\n"), args.fdt_sha256, args.pool_phys, args.dma_base)
    except (OSError, ValueError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")
    print("PASS saved one-job receipt: same-boot owner, retired generation 1 and 6144 exact INT32 words")


if __name__ == "__main__":
    main()
