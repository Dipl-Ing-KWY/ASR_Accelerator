# Saved SMP resource boot review

The saved capture from `build/w0-smp-detached/20261205-001453-9e4ca6319ab9` passed all five resource checks after offline parsing. The original launch checker remains `BLOCKED` with UART exit 1. Its contiguous-SMP checker rejected the interleaving. The original `result.json`, `abort`, and `build/w0-smp-detached/active` remain in place. The new receipt is an offline result in a separate directory. Root owns any decision about the live session and fence.

| Check | Result | Observed evidence |
| --- | --- | --- |
| PA and CPU0 entry | PASS | Independent host recheck found all three exact PA files, one resume and `RESOURCE_XSDB_END`. |
| SMP | PASS | One pinned Linux banner, CPU1 startup, two CPUs brought up, `0-1` online and 4,096 matching affinity samples per core. |
| FDT and owner | PASS | In-boot raw FDT SHA-256 `fac3f7bd6121544cd334eca4337f6e2e35f7c5b9099ae1cc44537d4723c6b575` matched the manifest and PA bytes. PID 1 reported `owner_absent=1`. |
| Linux clock | PASS | CCF enabled at `99999999` Hz and matching SLCR-derived nominal rate. No frequency measurement was made. |
| Linux IRQ resource | PASS | W0 MMIO `0x43c40000–0x43c4ffff`, virq 28, GIC INTID 63, level-high, disabled and no action. This boot provides a mapping snapshot. |
| DDR exclusion | PASS | Kernel registered `ffn3@ffc0000` as no-map and non-reusable over `[0x0ffc0000,0x10000000)`. `/proc/iomem` shows System RAM `[0x08000000,0x0ffc0000)`. CMA is `[0x0ec00000,0x0fc00000)` with node `-1`, disjoint from the observation pool. |
| Physical IRQ delivery and DMA | SKIP | The resource-only boot waited for neither and submitted no FFN3 job. |

The grammar matches the exact taint record between `CPU_ONLI` and `NE=0-1` on lines 163–164. It requires the complete observer record from `mmio` through `mode` between `CPU_AFFIN` and the CPU1 suffix on lines 166–167. The parser checks unique original fragments, their order, and the single kernel and `/init` sequence. It keeps both printk records in their captured positions. The SMP completion, FDT digest, I/O memory capture and owner-absence footer remain ordered on the wire. The placement of printk before the digest on the wire establishes no reverse causal order. The pinned PID 1 checks both cores, reads the raw FDT and writes its digest before calling `finit_module`. Standalone observer records still have to appear after the digest. The raw capture is copied byte-for-byte, and only CRLF is normalized for in-memory matching.

```powershell
$run = 'build/w0-smp-detached/20261205-001453-9e4ca6319ab9'
D:/Python/python.exe -B scripts/verification/run_w0_board_batch.py resources build/w0-resource-console-r43-repeat --resource-bundle build/w0-resource-boot-final-01 --uart-log "$run/uart.raw.log"
D:/Python/python.exe -B tests/dma/board/test_w0_resource_boot.py -v
D:/Python/python.exe -B tests/dma/board/test_w0_board_batch.py -q
```

| File | SHA-256 |
| --- | --- |
| Original `uart.raw.log` | `d9ed714e13dc6de51dfebe515a09bc872ffb6e979bf4d073824b7e7d492bea87` |
| Original `xsdb.log` | `947d22b1d19fcebb581a837eab82f28667c3b15ca35cce6d7b6050b4a304c6f4` |
| Original `result.json` | `25a859175fe4ae7ce5236d91945d7555e5fed12b10e9b12918227c7246cc93b0` |
| Original active fence | `f8756e1a210fe5afeab72fb3e926cc344c37f1c483b7c70f01087a9ede9acfc9` |
| New `build/w0-resource-console-r43-review/receipt.json` | `9ee86a6c08409d530cf8dae10cc34456a04b30e0435a2fe7a5437e33293e72b5` |

Seven resource-parser tests and eight batch regressions passed. The fixtures cover duplicated or changed fragments, an incomplete kernel record, a second boot, bad owner or FDT evidence, IRQ mismatch, invalid signed CMA nodes and memory overlap. For a future authorized diagnostic image, send PID 1 evidence through `/dev/kmsg` as complete printk records so it shares the kernel's record queue with the module. This review changes only offline analysis. It did not touch the running Linux, UART, debugger, VM or SD, and produced no admission attestation.
