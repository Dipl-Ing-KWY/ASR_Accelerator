# U2 final snapshot rebind

## Bound source and specification

- Candidate: `06db1b7e3f45a6fdff496fda555b02afb5a485e0`, detached worktree `source-06db/`; all nine reviewed/used source files match commit blobs. HEAD of the detached worktree remained at that commit through the runs. Per-file SHA-256 values are in `manifest.json`.
- Frozen plan: v2 §6 from `55d0b34d2f488c1f41025359708531b45d8c530e`, blob `d15d1529ce9067fba5e7e573ad63723e09020a06`; development plan §§14–15. U0a oracle input hash `ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132`, T0a ledger and P1-006 bundle identities are pinned in the manifest.

## Results

| Acceptance area | Status | Evidence |
|---|---|---|
| Stock P5-001a real ORT variable-B behavior | PASS | `p5-06db/results.json`, full `p5-06db/test.log`. Stock Windows ORT 1.24.4 test passed, including same-shape B mutation and INT64 result comparison. |
| T5 exact FILL/HIT bytes, original A/Za | PASS | `t5-case-06db/test.log`; 24 works/projection, P1 TX 1,011,904 B, P2 TX 266,432 B. Candidate outputs matched independent U0a oracle bytes exactly. |
| T5 alternate A/Za and restore | PASS | Independent overlay built from original U0a oracle packet bytes, changing Za and each FILL A slice while preserving B/HIT segments; both projections matched candidate output byte-for-byte, then restored exactly. |
| T5 reusable slot exclusivity and reuse | PASS | Same real T5 case rejected overlap, retained its allocation address across leases, released after an injected local exception, and accepted alternate then original input. `run_u2_reusable_buffer.py` synthetic lease API test also PASS. |
| Generic compatibility regression on 5a2c918 | FAIL as expected | `p5-5a/results.json`, `p5-5a-run.log`: stock P5-001a rejected B changes with `fixed weight identity mismatch`. The corrected 06db commit passes this regression. |
| ARM32 / board / performance / deployable | NOT_RUN here / false | Parent is handling board separately. This candidate remains `deployable=false`. |

The P5 test used the fixed original ONNX model (SHA-256 `68c9…a84a`), manifest-locked 8×8 bundle and capture, ORT 1.24.4, and LLVM-MinGW Clang 22.1.8. Those assets and hashes are captured in fixture/source manifests. The T5 checker derived its expected original byte stream from the bound U0a oracle; alternate expectations were independently overlaid using the frozen T5 work ledger and K-slice layout. The checker did not use the U2 implementation as its expected-byte source.

## Commands and logs

- P5-001a: see `p5-06db-command.txt`; full console output in `p5-06db-run.log`; per-step raw output in `p5-06db/`.
- Synthetic lease: command is recorded in `lease-06db-run.log`; compile and test logs/result are in `lease-06db/`.
- T5 independent bytes: preparation command is recorded by `t5-case-prepare-03.log`; compile command is in `t5-case-compile-command.txt`; compile/run logs are in `t5-case-06db/`.
- The earlier 5a run is preserved as the observed regression. A true pre-U2 `53c3208` run was blocked before compile because the original model was absent from that worktree; it was not needed for this final rebind.

All verification reports and generated inputs/outputs from this rebind are under this directory. No tracked code or test files were changed.

## Oracle checker iteration

An initial alternate-input expectation incorrectly treated the FILL A panel as one contiguous block. The independent byte comparison failed at byte 1032, where the frozen T5 format begins the next B/A slice pair. I corrected the checker to overlay each 16×64 A slice at the frozen interleaved A/B K-slice stride; the final independent reference then matched both candidate projections. Initial diagnostic artifacts remain in `t5-case-prepare.log`, `t5-case-prepare-02.log`, `t5-case-06db/test-debug.log`; final PASS evidence is `t5-case-prepare-03.log` and `t5-case-06db/test.log`.
