# V06-08 W0 FFN3 register transaction

Baseline `730566ebab80f94de4a796ffc02264530fe55488`. This slice adds an injected C register transaction for the existing fixed FFN3 backing and submit core. There is no registered endpoint or live platform backend. The probe shares the byte offsets and retains its read-only register access.

## Contract

The W0 RTL permits full-width writes to the seven descriptor shadows while READY. The FFN3 order is node, generation low/high, A, B, C, and Za at byte offsets 28 through 52, then START at control offset 16 with value 1. The provider needs the same sealed backing and live clock/identity before START. External IRQ observation uses a hook. The RTL exposes no IRQ register.

The XSim receipt records generation 1, COMPLETE, error 0, node 2, read/write totals 143,360/24,576 and pending counts 0/0. Command 4 changes COMPLETE to READY and deasserts the RTL IRQ. In ISOLATED, command 4 clears the IRQ while leaving the state isolated, so that path cannot serve as successful ACK. The read/write byte counters can retain their values while READY. The existing submit core requires matching terminal, DMA drain before ACK, and handler quiescence and CPU cache acquisition before publishing C.

## Reproduce

Run from the isolated checkout with a fresh ignored output directory. The receipt option verifies the existing generation-1 files against the tracked manifest. It performs no simulation run. Omit the receipt option to check the RTL and receipt exporter directly when the old build directory is unavailable.

```powershell
$cc = 'D:/Github_Project/ASR_Accelerator/build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe'
$arm = 'D:/vivado/2025.2/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-gcc.exe'
python -B scripts/verification/run_ffn3_submit_core.py --registers --cc $cc --arm-cc $arm `
    --xsim-receipt build/ffn3-runtime-repro/rtl0 --out build/ffn3-registers-final
if ($LASTEXITCODE -ne 0) { throw 'W0 register transaction verification failed' }
```

The HOST suite drove the actual submit core, sealed backing guard and new register callbacks with a synthetic register bank and simulated OS hooks. It checks the complete write order and values, the terminal read order, and drain → ACK → handler synchronization → CPU acquisition. The late-clock, late-token and late-backing cases allow the seven shadow writes and prevent START. The ACK-to-ISOLATED case clears the modeled line and still prevents handler synchronization and C publication.

```text
PASS W0 C offsets match RTL decode, shadow writes, START/ACK and XSim terminal export
PASS archived XSim generation-1 descriptor, identity, terminal and ACK fingerprints
PASS W0 register HOST: exact shadow/START/terminal/ACK transaction; 10 fail-closed clock/ABI/backing/generation/IRQ/quiescence, late-drift, and ACK-state cases; no physical backend
```

The submit core, backing guard and register transaction also compiled as freestanding Cortex-A9 ARMv7 EABI soft-float objects with the installed UAPI headers. Configured kernel compilation and runtime validation remain deferred. Separate GPT-6 Luna High roles implemented and independently verified the slice under the GPT-6.2 Sol Medium supervisor configuration. The independent HOST run used the same command with `--cc C:\MinGW\bin\gcc.exe`, `--out build/ffn3-register-review-final` and no ARM flag. [Compiler, object and historical receipt fingerprints](inputs.json)

## Handoff

The OS provider still needs an exact boot-attested, dedicated HP0 allocation with permanent owner lifetime and exclusive IRQ. It must bind ordered Linux register operations and coherent or synchronized DMA buffers to the core lock, with a timed IRQ wait, device ACK/readback, handler synchronization, and CPU visibility. The IRQ handler must be able to run without the process-context owner lock. The provider also needs live clock/identity evidence and must keep the owner and backing pinned through ambiguous results and OFFLINE. Once authorized on the functional board, accept one captured fixed FFN3 job only after matching the register transcript, exact terminal/ACK, proven DMA/IRQ/cache retirement, and all 6,144 INT32 values. [Historical HOST/XSim receipt](../20261203-v06-08-ffn3-integration/summary.md) · [Backing gate](../20261204-v06-08-ffn3-backing/summary.md)
