# Private W0 owner link and one cold SMP job

The next action is one privately reviewed ARM compile/link in the offline Navigator-PetaLinux-2025.2 VM. The existing diagnostic kernel has a zero owner seed. Preserve its live resource-only session, blocked receipt and active fence. Once the new link passes review, one cold/no-SD owner boot covers all pre-START observations and the subsequent one-shot job.

## Reviewed inputs

- Independent archive extraction checked all payloads and scalar arithmetic reproduced all 6,144 signed INT32 words. The fresh ARM PID 1 build, DTB, initrd and manifest matched the existing staged bytes. Exact initrd SHA-256 `f2a37f83bc5f957ec21ddd767fe3b5542e02ed7324efb456c0cec086dfefab53`, DTB `3635087ccd9447e08e8ed7ee7356ead5a9fc7cb470b812149ca3ffc59e853fd5`, manifest `759ecd997ea6f5b25bb87090f44d84a3a0f19e4f77e79f7a724e230204f7e89f`. [Original one-job evidence](one-job.md)
- The exact FDT matches the pinned SMP policy and its resource delta. It enables both cores, uses `console=ttyPS0,115200 earlycon rdinit=/init ip=off`, disables MMC, networking and competing DMA nodes, and adds named `ffn3` backing for W0. W0 occupies `[0x43c40000,0x43c50000)`, with GIC cells `<0 31 4>` and no alternate SPI31 claimant. The reviewed route has no `dma-ranges` or IOMMU specifier. Both routed HP0 movers decode `[0,0x40000000)`. Architectural DDR starts at 1 MiB. Restrict the proposed identity map further to the observed bank `[0x08000000,0x10000000)`, excluding low aliases and high OCM. [Routed and architectural evidence](linux-resource-review.md)
- The `no-map`, non-reusable pool is `[0x0ffc0000,0x10000000)`. With 4 KiB pages the `0x29000` arena rounds to order 6, exactly 256 KiB. Expected translated A/B/C intervals are `[0x0ffc0000,0x0ffc5000)`, `[0x0ffc5000,0x0ffe3000)`, `[0x0ffe3000,0x0ffe9000)`. The unused tail remains inside the single allocated span. The controlled root device has no OF DMA range map. The pinned direct DMA helper then translates physical addresses identically. The owner checks attachment identity and the full acquired span and DMA handle. The pinned local archives `kernel-review.tar` and `arm-of-review.tar` matched `cc6d2e214ee1d4be85f76a7f8890270b43d54bbd9a62ec2ca827058851db286a` and `41e9eda172f193eb2982545121974d59f2cebf67e2830e9294d3cf0f98a6bfb4`. They omit `kernel/dma/coherent.c` and `drivers/of/of_reserved_mem.c`. The new runner exports those exact pinned sources. Check disabled-node zero return, hidden attachment conflict, bitmap order rounding and device base plus allocation offset before the board step.
- The old ELF/map and wrapper ELF/zImage pairs passed. Page tables use `[0x08004000,0x08008000)`, Image and BSS `[0x08008000,0x08c64710)`, wrapper and workspace starting at `0x0a100000`, FDT `[0x0b000000,0x0b0039ea)` and initrd `[0x0b010000,0x0b0cb690)`. The new reviewer derives final ends from the new binaries and symbols, checks the reserved stack plus workspace and guard, and requires the no-self-copy decompressor branch. Linux's normal Zynq SMP secondary-start sequence uses low reset-vector scratch after the FSBL tail. [Original SMP handoff](linux-resource-launch.md)

## One private relink

```powershell
$py = 'D:/Python/python.exe'
& $py -B scripts/verification/review_w0_one_job_owner.py
git archive --format=tar -o build/w0-owner-inputs.tar HEAD ps/driver ps/include scripts/build/build_w0_ffn3_builtin_review.sh scripts/build/build_w0_one_job_owner.sh reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz
Get-FileHash build/w0-owner-inputs.tar,build/w0-one-job-r44-review/reference-one-job.dtb
```

Transfer the source archive, exact staged DTB and independently reviewed private header into fresh guest staging. Verify transfer hashes. The header defines `ASR_W0_BOARD_NODE_PATH` as `"/matrix@43c40000"` and `ASR_W0_BOARD_POOL_PATH` as `"/reserved-memory/ffn3@ffc0000"`. In the `ASR_W0_BOARD_CONFIG` initializer supply the FDT's 32 SHA-256 bytes, `.pool_name = "ffn3"`, `.regs_phys = 0x43c40000`, `.regs_bytes = 0x10000`, `.pool_phys = 0x0ffc0000`, `.pool_dma = 0x0ffc0000`, `.pool_bytes = 0x40000` and `0x08000000` for each of `.ddr_start`, `.ddr_bytes`, `.hp0_dma_start`, `.hp0_dma_bytes`, `.map_phys`, `.map_dma`, `.map_bytes`. The experimental enable and four independent review predicates require review of boot identity, placement, exclusive IRQ and no-IOMMU sourcing plus exclusive custody for the intended session. The image independently checks its raw FDT, live clock, PL ABI, actual named attachment and allocated DMA handle, fresh IRQ domain/INTID/trigger and exclusive registration. The observer virq is excluded from all build inputs. This run created no positive header.

```bash
set -Eeuo pipefail
stage=/home/ubuntu/asr-w0-owner-stage-01
project=/home/ubuntu/navigator-sd-firstboot-r2/navigator-linux
shared="$project/build/tmp/work-shared/zynq-generic-7z020"
out=/home/ubuntu/asr-w0-owner-link-01
# stage/repo is the extracted archive and stage/bundle holds the DTB and asr_w0_boot_attestation.h.
# Put the original project ARM GCC on PATH using the local PetaLinux SDK environment.
cross="$(command -v arm-amd-linux-gnueabi-gcc)"
cross="${cross%gcc}"
: "${APPROVED_OWNER_HEADER_SHA256:?independently reviewed header required}"
bash "$stage/repo/scripts/build/build_w0_one_job_owner.sh" \
  "$shared/kernel-source" "$cross" "$shared/kernel-build-artifacts" \
  "$stage/repo" "$stage/bundle" "$out" "$APPROVED_OWNER_HEADER_SHA256"
(cd "$out/evidence" && find . -maxdepth 1 -type f -print0 | sort -z | xargs -0 sha256sum > ../SHA256SUMS)
touch "$out/COMPLETE"
tar -C "$out" -czf "$stage/owner-evidence.tar.gz" COMPLETE SHA256SUMS evidence
sha256sum "$stage/owner-evidence.tar.gz"
```

The runner pins Linux 31626ef92, source tree, original stock config and prepared symbol table, ARM GCC 13.4.0, exact overlay-off resolved and embedded config, link symbols and exact DT. The default invocation passes an empty attestation directory. Export and gracefully shut down the VM. Verify archive hash, `COMPLETE` and every listed member. Inspect the exported allocator/OF sources, config, owner symbol/map and init disassembly. Independently review final relocation, payload and accepted header before preserving the review digest.

```powershell
$link = 'build/w0-owner-link-01/evidence'
& $py -B scripts/verification/review_w0_one_job_owner.py --link $link --attestation-sha256 $approvedHeaderSha |
    Set-Content -Encoding ascii "$link/owner-launch-review.json"
if ($LASTEXITCODE) { throw 'Owner link review failed' }
Get-FileHash "$link/owner-launch-review.json"
```

## Root-only live gate after the link passes

Quiesce and cold-power the previous diagnostic under root custody, with SD absent and JTAG selected. Archive the existing fence only after resolving the live session. Apply the established cold FSBL prepare/program/release stages to the exact pinned bitstream once. Require EOS, the FSBL's actual PCFG_DONE branch and post-config readbacks, then halt at `0xe3c8`. Use the current cold helper hash from the AP0 handoff and stop on ambiguous debugger responses pending independently confirmed state. The owner launcher incorporates the unforced nine-word AP0 gate in its single connection. [Cold sequence](cold-pl.md) · [Current helper hash and AP0 path](ap0-id.md)

```powershell
& $py -B scripts/verification/run_w0_one_job_target.py --confirm-fresh-exclusive-owner-cold-jtag-no-sd --link $link --review-sha256 $independentlyReviewedLaunchReviewSha
```

The detached run starts UART receive first and checks the cold state, clock, W0 identity, idle and quiescence. It steps only the reviewed CPU0 tail, loads three exact PA files with 32 KiB word chunks and byte tails, validates full readback hashes independently and issues one SMP entry. It keeps the fence on failure and success. No job is issued at boot. Review `owner-ready.json` and its bound raw snapshot promptly. Require two cores exercising affinity, nominal and CCF 99,999,999 Hz, W0 ABI 1 with build `f6060002`, exact FDT, disjoint CMA and dedicated lease, and freshly resolved level-high GIC INTID 63. Physical IRQ delivery and DMA behavior follow at the job gate.

```powershell
$run = '<run-id printed by STARTED>'
$dir = "build/w0-smp-detached/$run"
Get-Content "$dir/owner-ready.json"
# After examining the bound snapshot, pass the independently accepted digest.
& $py -B scripts/verification/run_w0_one_job_target.py --confirm-one-job $run --ready-sha256 $reviewedReadySha
Get-Content "$dir/result.json"
```

The receiver accepts one atomic run permit and sends `RUN W0 FFN3 ONCE`. It refuses an expired or aborted permit. Preserve raw UART, PA readbacks, logs and final JSON. PASS requires generation 1, COMPLETE, reads 143,360, writes 24,576, error and pending counts zero, IRQ handler synchronization, coherent CPU acquisition, CLI comparison of all 6,144 signed INT32 values and zero child exit. Stop on failure or uncertainty and preserve the fence and quarantine. A direct HP0 bus trace remains separate.

## Validation

The exact reference replay passed. Five owner evidence tests covered real bytes, the compressed wrapper, invalid clock/build/INTID, CMA overlap, argument isolation and one atomic confirmation. GCC HOST PID1 passed nine cases. Eleven resource-launch fixture tests and four detached runner tests passed. Fresh local Cortex-A9 PID1, initrd, DTB and manifest matched the archived staging. Bash and PowerShell syntax passed. The previous active fence, UART and blocked receipt hashes remain `f8756e1a210fe5afeab72fb3e926cc344c37f1c483b7c70f01087a9ede9acfc9`, `d9ed714e13dc6de51dfebe515a09bc872ffb6e979bf4d073824b7e7d492bea87` and `25a859175fe4ae7ce5236d91945d7555efed12b10e9b12918227c7246cc93b0`. The exact new kernel owner compile/link and physical gates remain pending. No SD, board, debugger, UART or VM was accessed.
