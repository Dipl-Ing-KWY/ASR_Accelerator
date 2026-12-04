"""Validate same-stream SMP and non-submitting Linux resource observations."""

import json
import re

import stage_w0_resource_review as review


GROUPS = ("resource-smp", "resource-fdt", "linux-ccf", "linux-irq", "linux-pool")
MANIFEST_SHA256 = "4db8207d9b96c82b1bc70d5723120add1c32cef9a513cedbb2daf5d3d3b9ee00"
TAINT = "w0_resource_observer: loading out-of-tree module taints kernel."
RESOURCE_MARKER = "ASR_W0_RESOURCE_ONLY "
HEX = r"[0-9a-f]"
RESOURCE_FIELDS = (
    ("mmio", rf"{HEX}{{8}}-{HEX}{{8}}"), ("virq", r"[0-9]+"), ("hwirq", r"[0-9]+"),
    ("type", r"[0-9]+"), ("disabled", r"[01]"), ("action", r"[01]"),
    ("pool", rf"{HEX}{{8}}-{HEX}{{8}}"), ("nomap_dt", r"[01]"), ("ccf_hz", r"[0-9]+"),
    ("nominal_hz", r"[0-9]+"), ("ccf_enabled", r"[01]"),
    *((key, rf"{HEX}{{8}}") for key in ("ctrl", "pll", "lock", "gate", "mode")),
)
RESOURCE_RECORD = RESOURCE_MARKER + " ".join(f"{key}=(?P<{key}>{pattern})" for key, pattern in RESOURCE_FIELDS)
SMP_PREFIX = "ASR_SMP_DIAG_BEGIN v=1\nCMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off\n"
CPU0 = "CPU_AFFINITY cpu=0 observed=0 iterations=4096\n"
CPU1 = "CPU_AFFINITY cpu=1 observed=1 iterations=4096\n"
SMP_END = "ASR_SMP_DIAG_DONE online=0-1\n"
CONTIGUOUS = re.escape(SMP_PREFIX + "CPU_ONLINE=0-1\n" + CPU0 + CPU1 + SMP_END)
INTERLEAVED = (re.escape(SMP_PREFIX + "CPU_ONLI" + TAINT + "\nNE=0-1\n" + CPU0 + "CPU_AFFIN")
               + RESOURCE_RECORD + re.escape("\nITY cpu=1 observed=1 iterations=4096\n" + SMP_END))


def bound_fdt(bundle):
    manifest = json.loads(review.verified_bytes(bundle / "manifest.json", MANIFEST_SHA256))
    if (manifest.get("profile") != "W0_SMP_RESOURCE_OBSERVATION_V1" or
            manifest.get("positive_attestation") is not False):
        raise ValueError("unexpected observation bundle profile")
    entries = manifest["artifacts"]
    for name in ("zImage", "resource-observe.dtb", "initrd.cpio.gz"):
        path = bundle / name
        data = review.verified_bytes(path, entries[name]["sha256"])
        if len(data) != entries[name]["bytes"]:
            raise ValueError(f"{name} size mismatch")
    if entries["zImage"]["sha256"] != review.PINNED["fit-review/kernel.payload"]:
        raise ValueError("wrong resource boot kernel")
    base = review.SMP / "direct-smp-diag.dtb"
    review.verify(review.verified_bytes(base, review.INPUTS[base]),
                  (bundle / "resource-observe.dtb").read_bytes(), entries["initrd.cpio.gz"]["bytes"])
    return entries["resource-observe.dtb"]["sha256"]


def once(text, regex):
    matches = list(re.finditer(regex, text, re.M))
    if len(matches) != 1:
        raise ValueError("required single resource marker missing or ambiguous")
    return matches[0]


def smp_witness(text):
    entry = once(text, r"^Booting Linux on physical CPU 0x0$")
    boot = once(text, r"^Linux version [^\n]+$")
    cpu1 = once(text, r"^CPU1:.*cpu\s+1,\s*socket\s+0,\s*mpidr\s+80000001$")
    smp = once(text, r"^smp: Brought up 1 node, 2 CPUs$")
    init = once(text, r"^Run /init as init process$")
    witness = once(text, rf"^(?:{CONTIGUOUS}|{INTERLEAVED})")
    if not boot[0].startswith("Linux version 6.12.40-xilinx-g31626ef92ff1 ") or not (
            entry.start() < boot.start() < cpu1.start() < smp.start() < init.start() < witness.start()):
        raise ValueError("kernel, two-core bring-up and PID 1 are not one ordered boot")
    for token, count in (("ASR_SMP_DIAG_BEGIN", 1), ("ASR_SMP_DIAG_DONE", 1), ("CMDLINE=", 1),
                         ("CPU_ONLI", 1), ("CPU_AFFIN", 2)):
        if text.count(token) != count:
            raise ValueError(f"duplicate or ambiguous SMP fragment: {token}")
    if witness.group("mmio") is not None:
        if text.count(TAINT) != 1 or text.count(RESOURCE_MARKER) != 1:
            raise ValueError("embedded printk records are absent or ambiguous")
        once(text, r"^NE=0-1$")
        once(text, r"^ITY cpu=1 observed=1 iterations=4096$")
    return witness


def within_boot(text, fdt_sha, smp):
    if "ASR_W0_RESOURCE_BLOCKED" in text:
        raise ValueError("resource PID 1 or module reported a failure")
    digest = once(text, r"^ASR_W0_RESOURCE_FDT_SHA256=([0-9a-f]{64})$")
    start = once(text, r"^ASR_W0_RESOURCE_IOMEM_BEGIN$")
    stop = once(text, r"^ASR_W0_RESOURCE_IOMEM_END$")
    done = once(text, r"^ASR_W0_RESOURCE_USER_DONE owner_absent=1$\n")
    if text.count(RESOURCE_MARKER) != 1 or text.count("ASR_W0_RESOURCE_USER_DONE ") != 1:
        raise ValueError("resource record or owner state is absent or ambiguous")
    if not smp.end() <= digest.start() < start.start() < stop.start() < done.start():
        raise ValueError("resource evidence is outside the completed SMP observation sequence")
    if digest[1] != fdt_sha:
        raise ValueError("same-boot raw FDT SHA-256 differs")
    if smp.group("mmio") is not None:
        # The complete printk record occupies its original CPU1-fragment gap.
        # The pinned PID 1 verifies SMP and reads the FDT before finit_module.
        # Console byte order alone does not establish that causal sequence.
        record = smp
    else:
        record = once(text, rf"^{RESOURCE_RECORD}$")
        if not digest.end() < record.start() < start.start():
            raise ValueError("standalone module record is outside the resource observation sequence")
    return record.groupdict(), text[start.end():stop.start()]


def check_clock(fields):
    expected = {"ccf_hz": "99999999", "nominal_hz": "99999999", "ccf_enabled": "1",
                "ctrl": "00300600", "lock": "0000003f", "gate": "00000000", "mode": "00000000"}
    if any(fields.get(key) != value for key, value in expected.items()) or fields.get("pll") not in {
            "00036000", "00036008"}:
        raise ValueError("CCF/nominal PS FCLK0 differs")


def check_irq(fields):
    expected = {"mmio": "43c40000-43c4ffff", "hwirq": "63", "type": "4", "disabled": "1", "action": "0"}
    if (any(fields.get(key) != value for key, value in expected.items()) or
            not re.fullmatch(r"[1-9]\d*", fields.get("virq", ""))):
        raise ValueError("Linux IRQ resource differs or has an action")


def check_pool(text, fields, iomem):
    a, b = review.POOL
    name = review.POOL_NAME
    if fields.get("pool") != f"{a:08x}-{b - 1:08x}" or fields.get("nomap_dt") != "1":
        raise ValueError("observer did not find the exact registered no-map pool")
    init_start = once(text, r"^Run /init as init process$").start()
    if re.search(r"OF: reserved mem:.*(?:OVERLAP DETECTED|failed to|unsupported node|invalid reg|compatible matching fail)", text):
        raise ValueError("Linux reported an early reserved-memory failure")
    pool_init = once(text, rf"^OF: reserved mem: initialized node {name}, compatible id shared-dma-pool$")
    pool_range = once(text, rf"^OF: reserved mem: (?:0x)?0*{a:x}\.\.(?:0x)?0*{b - 1:x} \(256 KiB\) nomap non-reusable {name}$")
    if not pool_init.start() < pool_range.start() < init_start:
        raise ValueError("reserved-memory records are outside early boot")
    ram = [(int(start, 16), int(end, 16) + 1) for start, end in
           re.findall(r"^\s*([0-9a-f]+)-([0-9a-f]+)\s*:\s*System RAM\s*$", iomem, re.M)]
    if ram != [(review.RAM[0], a)]:
        raise ValueError("System RAM differs from the SMP bank with the reserved pool excluded")
    match = once(text, r"^cma: Reserved ([0-9]+) MiB at (?:0x)?([0-9a-f]+) on node (?:-1|[0-9]+)$")
    if text.count("cma: Reserved ") != 1 or match.start() >= init_start:
        raise ValueError("duplicate or late CMA reservation")
    size = int(match[1]) << 20
    start = int(match[2], 16)
    if not review.RAM[0] <= start < start + size <= a:
        raise ValueError("CMA is outside System RAM or overlaps the reserved pool")
