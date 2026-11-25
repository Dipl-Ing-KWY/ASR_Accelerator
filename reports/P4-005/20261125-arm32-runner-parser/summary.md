# P4-005 ARM32 replay runner: offline parser validation

**Status:** offline runner/parser checks passed. Board execution is `NOT_RUN` because the board is physically disconnected. No hardware access, FPGA load, module load, or unload was attempted.

## Independent acceptance oracle

The runner is scoped to the frozen P4-005 sequence: OUT, FFN3, FFN3 no-TX abort, FFN3 retry after channel reacquisition, final safe stop, PASS. The AWK checker requires the exact ordered terminal rows and validates RX armed before START/TX, TX/RX/M6 events with matching tags and cookies, DMA completion state, M6 byte counts, timeout abort and recovery, local reset feedback, buffer release, and M6 identity (`fixture=f6000500`, `build=f6000004`, `config=f6000304`). It independently hashes all four byte ranges in the on-disk vector image and compares them with the kernel `VECTOR` trace.

The ARM32 runner requires `--run-projection`, checks the target kernel/module ABI, DMA provider and DT mapping, and validates the on-disk FPGA firmware and vector image against the supplied package SHA-256 values before module insertion. It saves complete before/after `dmesg`, extracted terminal rows, raw trace, input files and hashes under `reports/P4-005/<run_id>/`. It never unloads the module; quarantine or incomplete results remain loaded for inspection.

## Results

| Check | Result | Evidence |
|---|---|---|
| POSIX shell syntax | PASS | [`shell_syntax.log`](raw/shell_syntax.log) |
| Host parser fixtures: valid sequence accepted | PASS | [`accepted.log`](raw/fixtures/accepted.log) |
| Negative result row rejected | PASS | [`negative_marker.log`](raw/fixtures/negative_marker.log) |
| Negative byte/Golden hash rejected | PASS | [`negative_hash.log`](raw/fixtures/negative_hash.log) |
| Parser Python syntax | PASS | [`python_compile.log`](raw/python_compile.log) |
| Runner opt-in gate | PASS: missing opt-in rejected before target preflight | [`optin_guard.log`](raw/optin_guard.log) |
| Deployed package hashes | PASS: all `SHA256SUMS` entries verify | [`package_hashes.log`](raw/package_hashes.log) |
| Packaged runner/checker binding | PASS: both package copies match source SHA-256 | [`package_comparison.log`](raw/package_comparison.log) |
| Packaged checker fixtures | PASS: packaged checker accepted valid sequence and rejected both negatives | [`package-parser-test.log`](raw/package-parser-test.log) |
| ARM32 provider/DT/FPGA execution | NOT_RUN | Board disconnected; no target command was issued |

Full synthetic marker and raw trace fixtures are retained in [`raw/fixtures/`](raw/fixtures/), including the mutated negative inputs.
The same parser fixtures also ran against the exact packaged AWK checker; inputs and logs are retained in [`raw/package-fixtures/`](raw/package-fixtures/).

## Commands

```text
sh -n tests/dma/board/run_p4_005_projection_replay.sh
python -m py_compile tests/dma/board/test_p4_005_projection_replay_parser.py
python tests/dma/board/test_p4_005_projection_replay_parser.py --output-dir reports/P4-005/20261125-arm32-runner-parser/raw/fixtures
python tests/dma/board/test_p4_005_projection_replay_parser.py --checker artifacts/p4-005-navigator-projection-replay-20261125/check_p4_005_projection_replay.awk --output-dir reports/P4-005/20261125-arm32-runner-parser/raw/package-fixtures
sha256sum -c SHA256SUMS
$zero_sha = '0' * 64
sh tests/dma/board/run_p4_005_projection_replay.sh module.bin firmware.bin $zero_sha vectors.bin $zero_sha $zero_sha $zero_sha fixture_20261125 --no-opt-in
```

The last command intentionally used an invalid opt-in and returned exit 1 with `FAIL: explicit --run-projection opt-in required`; it stopped before root, path, or hardware preflight. No positive runner invocation was made.

## Snapshot binding

This workspace has no Git metadata, so the runner/parser verification binds to the SHA-256 snapshot recorded in [`snapshot.sha256`](snapshot.sha256) rather than a commit ID. This snapshot includes the P4-005 implementation/spec inputs and the runner/checker/test source. The offline fixture result does not establish board acceptance or G3.
