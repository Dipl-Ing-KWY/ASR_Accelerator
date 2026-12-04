# V06-08 fixed FFN3 kernel-facing submit core

Baseline `541ac0cf095d1b53f61a46ef740497f25536caeb`. The W0 probe remains read-only. This slice adds the shared C submission transaction and an explicit Kbuild object target. No module links it and no file operation, provider, or device registration reaches it. The prior 32-byte pointer-free submit request and userspace MatrixPort stay as shipped.

The internal dispatch takes an already copied kernel-memory request, checks the ioctl and byte count, and uses the existing FFN3 admission and retirement helpers under one permanently bound owner lock. The callback contract supplies exact staged A, sealed packed B and private C from a verified owner and pool. After device-side synchronization, the core checks the live clock and ABI immediately before the backend START call. The provider must repeat those checks at the actual write. Retirement requires the matching terminal, DMA drain, IRQ ACK and handler quiescence, then CPU visibility of C. A clean admission rejection leaves the owner available. An uncertain pin or any later transaction fault enters persistent OFFLINE and retains the backing. After successful retirement, C stays generation-bound and blocks reuse until consumption succeeds.

The provider must belong to a kernel owner independent of any file handle and removable binding. The injected backend in the test proves the core's ordering and decisions. The kernel `copy_from_user` bridge, DMA/cache implementation, interrupt action and boot-specific memory qualification still need that provider. [Existing userspace boundary](../20261204-v06-08-ffn3-linux-port/summary.md) · [Pinned Linux owner constraints](../20261203-v06-08-ffn3-lifetime-source/summary.md)

## Reproduce

Use an unused output path beneath this checkout's ignored `build/` directory.

```powershell
$cc = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe'
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-gcc.exe'
python -B scripts/verification/run_ffn3_submit_core.py --cc $cc --arm-cc $arm --out build/ffn3-submit-core-verified
if ($LASTEXITCODE -ne 0) { throw 'FFN3 submit core verification failed' }
```

The ARM pass is a freestanding Cortex-A9 object compile against installed Linux UAPI headers. The local pinned 6.12.40 archives contain review source subsets and prior build evidence. They lack the prepared source and generated headers needed for Kbuild here. Kernel compilation and target execution are deferred.

```text
PASS W0 FFN3 submit core HOST: 2 clean generations, exact 32-byte dispatch, live clock/ABI guard before START, 25 transaction fault cases plus consume failure, ordered drain/IRQ/cache barriers, persistent quarantine and no retry
PASS arm-amd-linux-gnueabi: core compiled as Cortex-A9 ARMv7 EABI soft-float object
```

Independent GPT-6 Luna High verification reran the final HOST suite with `python -B scripts/verification/run_ffn3_submit_core.py --cc C:\MinGW\bin\gcc.exe --out build/w0-submit-verify-agent-final-2` and got the same HOST PASS line. GPT-6.2 Sol Medium supervised and authored the final test fixture. A separate GPT-6 Luna High implementation role authored the core. [Compiler and object fingerprints](inputs.json)

## Next gate

Bind a concrete provider to the functional Linux baseline and a verified exclusive DDR-backed HP0 pool with lifetime independent of close, unbind and OFFLINE. Review that provider's hardware-side START, IRQ and cache semantics before enabling any endpoint. When the board is available and access is authorized, the first check is one captured FFN3 job with a live nominal-100-MHz/ABI witness, one matching terminal, DMA and IRQ drain, CPU acquisition, and all 6,144 exact INT32 values.
