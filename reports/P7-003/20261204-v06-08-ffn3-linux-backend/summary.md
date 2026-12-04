# V06-08 fixed FFN3 Linux backend

Source base `02bf341`. Linux API baseline `31626ef92ff11f9d3dee01926720572666fcc65a`. Scope is the existing functional Linux and W0 INT8 node 2. The normal build and legacy runtime still select their existing paths.

The experimental built-in owns the MMIO resource, private coherent backing and exclusive IRQ for the boot lifetime. Neither fd close nor protocol failure releases those resources. One fd can issue the opaque handles, seal the fixed packed B and stage exact A for each generation. The 32-byte submit ABI goes through the existing submit, backing and register cores. Only validated terminal counters and generation, mover retirement, ordered ACK/READY, IRQ deassertion plus handler synchronization, and coherent CPU acquisition make private C readable. Read consumes one generation. A timeout or uncertain submit never retries. There is no mmap, raw address or generic allocator fallback in this path.

## Local verification

Run from the checkout with the installed clang and matching ARM compiler; use fresh ignored output directories.

```powershell
$bin = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin'
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-'
python -B scripts/verification/run_ffn3_submit_core.py --linux-session --cc "$bin/clang.exe" --arm-cc "${arm}gcc.exe" --out build/ffn3-real-session-final
python -B scripts/verification/run_ffn3_submit_core.py --cc "$bin/clang.exe" --arm-cc "${arm}gcc.exe" --out build/ffn3-real-submit-final
python -B scripts/verification/run_ffn3_submit_core.py --backing --cc "$bin/clang.exe" --arm-cc "${arm}gcc.exe" --out build/ffn3-real-backing-final
python -B scripts/verification/run_ffn3_submit_core.py --registers --cc "$bin/clang.exe" --arm-cc "${arm}gcc.exe" --xsim-receipt build/ffn3-runtime-repro/rtl0 --out build/ffn3-real-registers
python -B scripts/verification/run_ffn3_linux_port.py --linux-one --cxx "$bin/clang++.exe" --arm-cxx "${arm}g++.exe" --out build/ffn3-real-hal-final
python -B scripts/benchmark/matrix_job_baseline.py --out build/ffn3-real-fixed-smoke
& "$bin/clang.exe" -std=c11 -O2 -Wall -Wextra -Werror -Ibuild/ffn3-real-session-final/host-uapi tests/dma/board/w0_fixed_smoke/replay.c -o build/ffn3-real-fixed-smoke/replay.exe
& build/ffn3-real-fixed-smoke/replay.exe reports/P7-001/20261201-u2-t5-byte-02/p2.a.bin build/ffn3-real-fixed-smoke/p2.bpanel.i8 build/ffn3-real-fixed-smoke/p2.c.i32le
```

- HOST session `PASS W0 Linux session HOST checks=28 lifecycle=1 uapi=1 sha256=1`. Independent MinGW run agreed. The two SHA-256 golden vectors include a multi-block message.
- HOST submit core passed two clean generations and 25 fault cases plus consume failure, including drain, IRQ, cache ordering, and persistent quarantine.
- HOST backing passed the dedicated-provision/submit integration and 13 denial cases including the fresh-private-pool offset-zero gate. HOST register transaction passed the exact shadow/START/terminal/ACK checks and 10 denial cases. The checker matched in-tree RTL definitions and the archived generation-1 XSim receipt. No new XSim run.
- HOST MatrixPort passed two exact INT32 oracle jobs with B reuse, clock revalidation, terminal/read failure quarantine and no retry. GCC 13.4.0 compiled the Cortex-A9 portable cores and hard-float userspace objects and linked the real Linux FD one-job binary (SHA-256 `32dc98f29b74fdd9ab83e5ce591245bab010ff4acb4cb238a65cdea79a3319fa`). Running that binary on functional Linux is deferred.
- Existing fixed smoke ran via its benchmark generator and the same `replay.c` under native Windows clang. `HOST: 12288 INT32 matched; 73728 logical M8 vectors` and `FFN3 HOST: 6144 Golden words; normal publish once; withheld B, missing IRQ exit and corrupt C quarantined; all retries denied`.
- GNU Make verified legacy/default, standalone probe and built-in selections. Probe plus backend and external-module backend both reject at Kbuild selection. The opt-in composite links the actual provider directly and has no weak activation hook.

Fixture SHA-256 values for captured A, packed B and C respectively are `0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c`, `3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36` and `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb`. The one-job CLI takes model-layout B (SHA-256 `3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3`) and the existing MatrixJobBackend packs it.

## Deferred Linux and board checks

The sibling pinned archives are source subsets and historic logs. They do not provide the prepared kernel tree, generated headers and `Module.symvers` used for the earlier external clock probe. The new permanent owner must be compiled and linked **built-in**, including the exact target DMA/OF APIs and IRQ chip support. A portable Cortex-A9 compile or userspace ELF link does not compile this kernel glue.

Later, with separate authorization, wire `ps/driver/` into the pinned built-in build and pass `ASR_W0_LINUX=1`. Keep `ASR_W0_REVIEW` off. Without a trusted generated `asr_w0_boot_attestation.h` from `ASR_W0_ATTEST_DIR`, initialization does not register a device. Supply the reviewed `ASR_W0_BOARD_CONFIG` initializer and absolute OF paths `ASR_W0_BOARD_NODE_PATH` and `ASR_W0_BOARD_POOL_PATH` only from exact boot evidence. A guessed FDT or a matching register ID is insufficient.

Admission evidence must bind the booted image and the exact FDT bytes Linux observes, the exclusive W0 resource and IRQ route, the routed DDR-to-HP0 translation and complete dedicated no-map arena reservation, the absence of competing consumers, direct access, PL reconfiguration and overlays, the no-IOMMU/coherent CPU mapping contract, page/order rounding, and a cold/quiescent ownership handoff. The provider requires the pool-only coherent allocator and rejects a default DMA or CMA pool. Confirm actual IRQ-chip support for distinguishing the asserted and deasserted level on this line while it is masked. A controller that cannot supply that evidence leaves the endpoint unavailable. A software pending bit alone cannot demonstrate line deassertion. There is no warm boot reuse absent independent drain/reset and reservation proof.

After these prerequisites and actual target build review, the minimum separately authorized board test is one fixed captured job on the functional Linux with the attested resources, explicit opt-in and no other owner. Run `w0-ffn3-one --experimental CAPTURED_A RAW_B GOLDEN_C_LE`. Require one matching terminal generation with exact byte counts and zero pending, observed IRQ/ACK/READY/quiescence before CPU acquisition, and all 6,144 exact INT32 words. Record fail-closed rejection without C on a bad precondition before broadening scope.
