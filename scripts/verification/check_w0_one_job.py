#!/usr/bin/env python3
"""Check a saved fixed-job console capture against separately reviewed owner facts."""

import argparse
from pathlib import Path
import re

from check_w0_resource_boot import once, smp_witness


READY = "ASR_W0_OWNER_READY "
RETIRED = "ASR_W0_JOB_RETIRED "
PROMPT = "ASR_W0_ONE_AWAIT_CONFIRM type RUN W0 FFN3 ONCE"
GOLDEN = "PASS W0 FFN3 Linux job: 1 retired generation, 6144 exact INT32 words"
EXIT = "ASR_W0_ONE_CHILD_EXIT_0"


def verify(text, fdt, phys, dma):
    if not re.fullmatch(r"[0-9a-f]{64}", fdt) or any(
            address & 0x3ffff or not 0 < address <= 0xfffc0000 for address in (phys, dma)):
        raise ValueError("invalid independently reviewed FDT or aligned owner range")
    if any(marker in text for marker in ("ASR_W0_ONE_STOPPED", "FFN3 Linux job failed:")):
        raise ValueError("first-job failure in the original console capture")
    for token in (READY, RETIRED, PROMPT, GOLDEN, EXIT):
        if text.count(token) != 1:
            raise ValueError(f"missing or duplicate record: {token.strip()}")
    smp = smp_witness(text)
    owner = once(text, rf"^{READY}fdt={fdt} virq=[1-9][0-9]* hwirq=63 pool_phys={phys:x} "
                 rf"alloc=262144 dma_a={dma:x} dma_b={dma + 20480:x} dma_c={dma + 143360:x}$")
    prompt = once(text, rf"^{re.escape(PROMPT)}$")
    retired = once(text, rf"^{RETIRED}gen=1 node=2 status=2 error=0 rd=143360 wr=24576 "
                   r"rd_pending=0 wr_pending=0 irq_quiesced=1 cpu_acquired=1$")
    golden = once(text, rf"^{re.escape(GOLDEN)}$")
    exit_ok = once(text, rf"^{re.escape(EXIT)}$\n")
    if not owner.start() < smp.start() < smp.end() <= prompt.start() < retired.start() < golden.start() < exit_ok.start():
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
