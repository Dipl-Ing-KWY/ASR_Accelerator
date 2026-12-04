# V06-08 fixed FFN3 Linux MatrixPort boundary

Baseline `657fbf59edcd2577dbfb4c9a6809598ab52288e1`. The W0 review driver checks the live clock, identity, READY counters, and exclusive IRQ resource. It requests the IRQ with `IRQF_NO_AUTOEN` and exposes no character device or session operations. The existing `ASR_MATRIX_SUBMIT_V1` defines a 32-byte pointer-free descriptor and has no handler. Those facts rule out wiring an active endpoint through the current probe.

The adapter accepts an explicitly enabled, injected kernel-session interface. No production runtime factory supplies one. It applies the shared nominal-100-MHz predicate and W0 identity and requires a capability contract for an exclusive IRQ and persistent, kernel-owned backing. It checks these on admission, before provisioning, and again before each submit. It provisions the fixed FFN3 buffers only after accepting the packed B digest. Its transaction uses sealed B and whole opaque handles. The only job descriptor is `asr_matrix_job_v1`. The response must echo it, report DONE with zero error and zero pending work, account for 143,360 read bytes and 24,576 written bytes, and carry the IRQ-quiescence and CPU-acquisition witnesses. An exact C read for that retired generation into private scratch precedes publication. Ambiguous operations fail closed. An adapter quarantine call is a request to the session, while the kernel must keep backing safe even if that call never arrives.

The capability and copy operations are a C++ test contract. The future driver must implement the live checks under its submit and ownership lock near START, serialize access to the exact sealed B and staged A, verify and retire the actual IRQ and DMA transaction, and bind C copy-out to its retired generation. A userspace snapshot cannot replace those obligations. The adapter exposes no address, mapping, file-open or ioctl implementation, and legacy Linux and sherpa mode selection remain in place.

## Results

The HOST suite exercised the real `MatrixJobBackend` with the injected session. It checked the default-off path, pre-allocation and renewed pre-submit attestation, opaque buffer and extent checks, B reuse, and both generations with 6,144 exact INT32 comparisons each. Rejection cases included stale or mismatched completion, bad status and transfer counts, missing IRQ/cache witnesses, ambiguous submit and partial C copy. They returned no invalid output and barred retry. The direct port test also checked that a short read leaves the caller's sentinel-filled C unchanged. The two positive jobs use archived A and a deterministic variant and share the archived B. The suite validates the pointer-free descriptor's size and request value at compile time. No ioctl was issued.

The Cortex-A9 check compiled three ARMv7 EABI hard-float userspace objects against the installed Linux headers. The check covered the adapter, the existing backend and the HOST test source. It covered neither kernel driver compilation nor execution on Linux.

```text
PASS FFN3 Linux MatrixPort HOST contract: opt-in and attestation fail-closed; fixed B reused; 2 exact INT32 host-oracle jobs; terminal/read failure matrix quarantined; clock/identity revalidated before submit; no retry or invalid output
PASS arm-amd-linux-gnueabi: 3 Cortex-A9 hard-float userspace objects compiled; execution deferred
```

The supervisor used the GPT-6.2 Sol Medium configuration and dispatched separate GPT-6 Luna High `asr_implement` and `asr_verify` roles. The verifier independently ran the HOST suite. [Toolchain, fixture and ARM object fingerprints](inputs.json)

## Reproduce

Run from the isolated checkout. The optional ARM pass compiles userspace objects with the already installed Vivado 2025.2 Cortex-A9 hard-float compiler and verifies ELF attributes. The Windows test uses local fixed-width Linux UAPI declarations and the ARM pass uses the installed Linux headers.

```powershell
$cxx = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-g++.exe'
python -B scripts/verification/run_ffn3_linux_port.py --cxx $cxx --arm-cxx $arm --out build/ffn3-linux-port-final
if ($LASTEXITCODE -ne 0) { throw 'FFN3 Linux MatrixPort verification failed' }
```

## Remaining physical gate

The missing kernel endpoint must provision its own fixed FFN3 arena inside an exclusive DDR-backed HP0 aperture and hold the DMA device, buffers and exclusive IRQ through close, unbind and OFFLINE. The pinned Linux review shows that driver release tears down devres and DMA configuration. The existing probe and a held platform-device reference cannot serve as that owner. Pool placement and active submit remain gated. After those lifetime and mapping requirements are established and board access is authorized, the first job is one captured FFN3 projection with live clock and ABI, one matching terminal, IRQ ACK/quiescence and CPU-visible C retirement, then comparison of all 6,144 exact INT32 values. [Pinned Linux lifetime review](../20261203-v06-08-ffn3-lifetime-source/summary.md) · [Allocation policy](../20261203-v06-08-ffn3-allocation-policy/summary.md)
