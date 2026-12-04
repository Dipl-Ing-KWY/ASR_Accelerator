"""Validate same-stream SMP and non-submitting Linux resource observations."""

import json
import re

import stage_w0_resource_review as review


GROUPS = ("resource-smp", "resource-fdt", "linux-ccf", "linux-irq", "linux-pool")
MANIFEST_SHA256 = "4db8207d9b96c82b1bc70d5723120add1c32cef9a513cedbb2daf5d3d3b9ee00"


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


def within_boot(text, fdt_sha):
    if "ASR_W0_RESOURCE_BLOCKED" in text:
        raise ValueError("resource PID 1 or module reported a failure")
    smp = once(text, r"^ASR_SMP_DIAG_DONE online=0-1$")
    digest = once(text, r"^ASR_W0_RESOURCE_FDT_SHA256=([0-9a-f]{64})$")
    obs = once(text, r"^.*\bASR_W0_RESOURCE_ONLY ([^\n]+)$")
    start = once(text, r"^ASR_W0_RESOURCE_IOMEM_BEGIN$")
    stop = once(text, r"^ASR_W0_RESOURCE_IOMEM_END$")
    done = once(text, r"^ASR_W0_RESOURCE_USER_DONE owner_absent=1$")
    if not smp.start() < digest.start() < obs.start() < start.start() < stop.start() < done.start():
        raise ValueError("resource evidence is outside the completed SMP observation sequence")
    if digest[1] != fdt_sha:
        raise ValueError("same-boot raw FDT SHA-256 differs")
    fields = dict(re.findall(r"(\w+)=([\w-]+)", obs[1]))
    if len(fields) != len(obs[1].split()):
        raise ValueError("malformed or duplicate module fields")
    return fields, text[start.end():stop.start()]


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
    if re.search(r"OF: reserved mem:.*(?:OVERLAP DETECTED|failed to|unsupported node|invalid reg|compatible matching fail)", text):
        raise ValueError("Linux reported an early reserved-memory failure")
    once(text, rf"^.*OF: reserved mem: initialized node {name}, compatible id shared-dma-pool$")
    once(text, rf"^.*OF: reserved mem: (?:0x)?0*{a:x}\.\.(?:0x)?0*{b - 1:x} \(256 KiB\) nomap non-reusable {name}$")
    ram = [(int(start, 16), int(end, 16) + 1) for start, end in
           re.findall(r"^\s*([0-9a-f]+)-([0-9a-f]+)\s*:\s*System RAM\s*$", iomem, re.M)]
    if not ram or any(start >= end or (start < b and a < end) for start, end in ram):
        raise ValueError("System RAM evidence absent or overlaps the reserved pool")
    cma = [(int(start, 16), int(size)) for size, start in
           re.findall(r"cma: Reserved (\d+) MiB at (?:0x)?([0-9a-f]+) on node \d+", text)]
    if not cma or any(not size or (start < b and a < start + size * (1 << 20)) for start, size in cma):
        raise ValueError("CMA evidence absent or overlaps the reserved pool")
