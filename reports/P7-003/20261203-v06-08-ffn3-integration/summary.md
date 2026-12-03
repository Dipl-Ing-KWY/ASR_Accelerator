# V06-08 guarded FFN3 host and RTL integration

The functional Linux baseline remains the physical target. This slice joins the portable PS owner to the W0 AXI-Lite simulation through a captured FFN3 projection. The original host replay generated the result in C, and the original DPI test drove internal pins. The new entry point connects resolved descriptor words to AXI-Lite and consumes the RTL's actual terminal and ACK readback. The Windows Icarus run exposed a fixture-path failure that could leave both RTL results and the in-testbench golden unknown while passing case equality. The independent Python scoreboard caught it. The fix uses literal behavioral fixture filenames, rejects unknown result words and preserves the event-ledger assertions using scalar counters. No target driver, DT, kernel or production RTL edit was needed.

## Contract exercised

- The current Custom Op and `MatrixJobBackend` accept U8 A with an explicit scalar Za, check the constant S8 B, and use an injected `MatrixPort`. The W0 module on the Linux baseline is a read-only review probe. It does not expose a working `MatrixPort` or issue START. The host bridge exercises the portable ownership and finish routines behind that proposed boundary.
- FFN3 node 2 is 32 × 640 × 192 with Za=1 and Zb=0. A has 20,480 row-major bytes and B has 122,880 bytes in `[panel,k,lane]` order, with 16 lanes per panel. C is 24,576 bytes of row-major little-endian INT32. The fixture script independently calculates INT64 dot products and checks the archived tile oracle before the RTL run.
- Host admission checks the 32-byte lease descriptor, generation and aligned DMA spans. It serializes resolved synthetic addresses into shadow offsets 28 through 52, with the simulation applying START at 16. The testbench reads the RTL identity quartet `4d4a5631 f6060001 f6064001 00000001` and the READY/error/pending state before START. Clock admission uses the shared nominal predicate against a synthetic 100 MHz register snapshot. No clock rate is measured.
- The RTL computes through M8 and emits 72-bit page-bounded commands against a behavioral DataMover transport. The test checks accepted read/write bytes, statuses, delayed final response, private C, IRQ and ACK. The host consumes the full terminal snapshot before modeled CPU acquisition and publication. RTL IRQ deassertion and modeled host handler exit supply offline evidence only. Physical interrupt synchronization, cache maintenance and backing lifetime require their own checks.

## Reproduce

```powershell
python -B scripts/verification/run_matrix_raw_loader.py --sim xsim --ffn3-host-replay
```

The passing run used NumPy 1.24.3, MinGW GCC 6.3.0 and XSim 2025.2 in behavioral mode. Icarus 12 elaborated the corrected replay, and its real-data run was stopped for local runtime before completion. The Windows host runner supplies two test-only Linux UAPI declarations and leaves each replay in an isolated ignored output directory. It does not install a runtime backend or issue an ioctl.

The simulation accepted 48 read commands for 143,360 bytes, 15,360 M8 vectors and 390 write commands including 12 short page fragments for 24,576 bytes. The terminal tuple was `1 2 0 2 143360 24576 0 0` and the ACK tuple was `1 0 0`. The latter records asserted IRQ before ACK, clear IRQ after ACK and READY state. The independent scoreboard and final host publication each matched all 6,144 INT32 words. The 50 MHz and identity fixtures produced no descriptor. RTL rejected a stale generation before another transfer. Replaying the same successful terminal with IRQ still asserted quarantined the separate negative host owner instance, published no C, and rejected a later valid ACK witness. [Exact run output](host-rtl.log)

| Fingerprint | SHA-256 or identity |
| --- | --- |
| Local start | `e316b84f9152ee21c08f2200894913f2e03e524a` |
| Existing functional Linux | `6.12.40-xilinx-g31626ef92ff1`, historical initial FDT `d57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e` |
| Archived 100 MHz route | DCP `c41c8eae7a37d3c060a2ae284d6ed0d7811dfbfec41b44d6cf442351debb791b` |
| Captured FFN3 A | `0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c` |
| Raw B / Bpanel | `3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3` / `3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36` |
| Independent row-major C | `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb` |
| Captured INT8 model / capture | `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a` / `fe479ea21b88e16ebbf665dc101e4892a6f6e9c790ccb666e744d8013cf438a3` |

These are identities for the archived baselines and fixture. The simulation makes no claim that a particular bitstream is currently loaded.

## Fixed audio and the next physical gate

The checkout lacks the runnable OS-matched Sherpa/ORT runtime and the matching model/audio files. The existing `OFFLINE_FIXED` backend is CPU reference execution. The current `HYBRID` CLI uses the legacy Linux projection backend. Neither selects W0. The historical CPU and CPU_CUSTOM board replays each decoded 30 chunks and produced 31 matching events over 305,835 samples. Those are CPU transcription results. This replay exercises neither audio transcription nor vendor DataMover IP or physical DMA. [Archived CPU transcription](../../P7-001/20261201-u0b-int8/cpu-custom-board-result.md)

After separate board approval, first confirm the functional boot and exact routed/DT ownership, bridge/reset readiness and the live 100 MHz clock predicate before reading W0 registers. The next active gate is one standalone FFN3 on an approved, single-owner Linux transport with real coherent or synchronized buffers and a verified HP0 translation. Require exactly one successful terminal/IRQ, ACK and handler exit, both DMA directions retired, and all 6,144 private C words equal to the pinned oracle before release. On error or uncertain completion keep the backing pinned and stop. The existing read-only probe does not provide active submit. No maintenance-kernel audit is needed for this offline milestone.

For the first audio comparison, stage the verified baseline runtime, original INT8 model, tokens and one fixed 16 kHz sample in RAM. The existing file-mode baseline command is below. Use the archived `sample-0.f32le` hash `d734f9b8b8754d08cce19d1536f33b1968a1ea7c4b43f3105458ea50c2e90518` and tokens hash `6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd`.

```sh
"$runtime" CPU_ONLY "$model" "$tokens" "$sample_f32le"
```

The accelerated counterpart needs a real W0 `MatrixPort` at the Custom Op seam and an FFN3-only graph/profile with the other operators on CPU. With that path available, rerun the identical sample, compare final text and capture the FFN3 job count and retirement evidence. The legacy `HYBRID` command cannot establish that W0 processed the sample.

Local GPT-6.2 Sol Medium supervised separate GPT-6 Luna High `asr_implement` and `asr_verify` roles. Independent verification recomputed the size and exact byte identity of the XSim private and host-published C files, checked terminal/ACK fields and confirmed the negative paths produced no publication or descriptor.
