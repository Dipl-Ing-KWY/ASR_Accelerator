# Fixed INT8 FFN3 one-job handoff

**Next safe action is the separately authorized private owner link.** The current RAM Linux has a compiled zero owner seed and an immutable FDT. It cannot admit the owner with a file or DT change at runtime. Preserve the running diagnostic, [saved capture and blocked receipt](linux-resource-console.md), and the active fence. Their original SHA-256 values were checked again. A future target run needs a fresh controlled cold/no-SD session because the owner is built-in and the allocation is boot-lifetime state. Warm reuse before a drain/reset witness is outside this handoff.

## Ready offline

`build/w0-one-job-r44-review` contains the exact userspace payload and an unselected reference DT. Independent archive extraction reproduced the pinned A, raw B, Golden and original ARM CLI bytes. A separate integer oracle computed all 6,144 words using unsigned A, Za 1, signed row-major B and no B zero-point, then compared the little-endian result with the pinned independent Golden. The archive has no observer, login shell or module loader. The ARM PID 1 uses the existing SMP check, mounts devtmpfs, requires the owner endpoint, flushes stale console input and waits up to 120 seconds for the one exact confirmation. It forks one fixed CLI, waits once and idles on success or failure. The CLI itself rechecks live capabilities, packs and seals B once, submits once, consumes private C once and compares every word. With no owner it stops before the confirmation prompt.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `initrd.cpio.gz` | 767632 | `f2a37f83bc5f957ec21ddd767fe3b5542e02ed7324efb456c0cec086dfefab53` |
| `reference-one-job.dtb` | 14826 | `3635087ccd9447e08e8ed7ee7356ead5a9fc7cb470b812149ca3ffc59e853fd5` |
| `manifest.json` | | `759ecd997ea6f5b25bb87090f44d84a3a0f19e4f77e79f7a724e230204f7e89f` |

Two staging runs matched byte-for-byte. The reference DT changes `linux,initrd-end` to `0x0b0cb690`; the exact interval `[0x0b010000,0x0b0cb690)` is disjoint for the linked reference kernel. The observed 256 KiB range remains a proposal for the final owner boot. No attestation or final owner image was produced. The final linked wrapper, its Image/BSS footprint, exact DT hash, HP0 apertures and reserved DDR exclusions must be independently rechecked. The earlier resource-only loader pins another kernel/DT/initrd set and will reject this package.

The owner source now resolves the virq from the immutable W0 node during the owner boot. It verifies the actual GIC domain, INTID 63, level-high type, disabled descriptor and no existing IRQ action before the usual exclusive `request_irq`. The observer's virq 28 is absent from the source and build inputs. Boot-time FDT hash, four private admission predicates, dedicated pool identity, no generic allocation fallback, and runtime clock/ABI gates remain required. The source logs the actual pool-only lease, freshly resolved IRQ and exact FDT once the owner endpoint exists. Its separate retirement record is emitted only after validated terminal counters, ordered ACK/READY and deassertion, Linux IRQ handler synchronization, coherent CPU acquire and publication. The source changes still need a configured ARM kernel compile/link.

## Owner boot and single acceptance

1. Review the final DT and payload intervals with the pinned Linux `31626ef92` source and existing private resolved config hash `a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8`. Bind the exact immutable DT, named pool, DDR/HP0 spans, translation and lack of competing owner to the independently authorized private `asr_w0_boot_attestation.h`. No observer virq belongs in that header. The kernel can then resolve the IRQ and verify the actual allocated DMA handle on the same future owner boot. The existing no-attestation review runner intentionally blanks `ASR_W0_ATTEST_DIR`. The required build is a separately authorized private relink with `ASR_W0_LINUX=1`, `ASR_W0_REVIEW` off and the independently supplied `ASR_W0_ATTEST_DIR`, using the existing config and compiler. Export and review vmlinux, zImage and wrapper evidence from that link before binding any loader.
2. After an independently authorized cold boot of that exact package, require the same-boot SMP and `ASR_W0_OWNER_READY` records. Compare FDT, pool physical address and all three DMA handles with the independently reviewed owner inputs. Validate the new virq mapping by physical INTID and trigger. This can share the one-job boot and precedes any START. Send `RUN W0 FFN3 ONCE` only after those checks and the explicit confirmation prompt. Stop on any mismatch, timeout or unknown retirement. The kernel retains the backing and IRQ ownership rather than retrying or freeing uncertain resources.
3. Keep the complete capture. Require exactly one generation-1 retirement with node 2, status COMPLETE, reads 143,360, writes 24,576, zero error and pending counts, IRQ quiescence and CPU acquire, followed by the exact Golden and successful child-exit records. The verifier takes expected FDT/physical/DMA facts from the separately reviewed owner package, never from the observer. The receipt covers the successful driver path and programmed DMA handles. A direct bus trace would require separate instrumentation.

```powershell
$arm = 'D:/vivado/2025.2/Vivado/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-'
D:/Python/python.exe -B scripts/verification/stage_w0_one_job.py build/w0-one-job-review-repeat --cross-prefix $arm
gcc -std=gnu11 -O2 -Wall -Wextra -Werror tests/dma/board/w0_fixed_smoke/one_job_init_test.c -o build/w0-one-job-review-repeat/gate-host.exe
& build/w0-one-job-review-repeat/gate-host.exe
D:/Python/python.exe -B tests/dma/board/test_w0_one_job_evidence.py -v
D:/Python/python.exe -B scripts/verification/check_w0_one_job.py $ownerUart --fdt-sha256 $reviewedFdt --pool-phys $reviewedPoolPhys --dma-base $reviewedDmaBase
```

HOST passed nine PID 1 cases and two evidence tests with targeted negatives, including a changed last Golden word, wrong DMA slot, wrong generation, missing IRQ/cache retirement and duplicate job completion. The existing MatrixPort passed two HOST oracle jobs with B reuse and linked a byte-identical static ARM CLI. Submit core, backing and register HOST suites passed, including 25 transaction, 13 backing and 15 register fault cases, and their freestanding Cortex-A9 objects compiled. The new ARM PID 1 was compiled and inspected. No VM, board, UART, debugger, storage or real DMA action ran. Physical IRQ delivery and the one-job Golden comparison on the board are pending.
