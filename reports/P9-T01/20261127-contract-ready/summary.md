# P9-T01 contract harness readiness

## Binding and status

- Specification oracle baseline remains `origin/main` `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`.
- Workspace source commit: `cf90696c73876d43f8353c0809c93a6776dab7bd`; validation harness is uncommitted and bound by `snapshot.sha256`.
- `tts_demo` currently present at `build/host/tts_win01/runtime/tts_demo.exe` has SHA-256 `2b9057b2e6772dfb8c986daefbf14862701bc7dfad819df0bce5038ae688a96a`. Its timestamp predates the latest `tts_engine.cc` / `tts_profile.cc` source edits, so it is **not bound** to the current implementation. No CLI or C++ contract run was made against it.
- Owner reports the current source snapshot is blocked on strict OOV handling in the AISHELL3 base lexicon. Awaiting repaired source and rebuilt binary before formal execution.

## Work completed

- Added `tts_engine_contract.cc` for `Prepare`, plan identity, cancel-before-Generate, cancellation from progress callback, two-block capacity/backpressure, audio lifetime after engine destruction, stale prepared handle rejection, asset hash rejection, and fractional `threads` / `speaker` rejection.
- Added `run_cli_acceptance.py`. The full suite covers typical and numeric positive text, `你好#$|世界`, valid first segment followed by OOV `龘`, malformed UTF-8, empty/NUL/control text, 201 scalars, 1025-byte guard, wrong asset hash, and fractional thread/speaker fields. It records exact command, cwd, binary/profile/input hashes, raw stdout/stderr, per-case outputs, and overall JSON summary.
- `--positive-only` supports explicitly exploratory runs. Full CLI acceptance uses both negative and positive cases and fails if any case disagrees with the independent oracle.
- Existing profile asset identity checks and oracle self-tests pass: 14 tests.

## Self-test command

```powershell
python -m unittest discover -s tests/ps_only/tts -p "test_*.py" -v
```

Run from `D:\Github_Project\ASR_Accelerator` with Python 3.11.5. Exit code 0; 14 tests passed. Full output: `oracle-tests.log`.

## Pending formal execution

The parent agent owns CMake linkage and the C++ runner. After the repaired build is available, bind its binary hash, source patch snapshot, and profile hash, then run the C++ contract executable and:

```powershell
python tests/ps_only/tts/run_cli_acceptance.py --binary <absolute-tts_demo> --profile <absolute-profile.json> --evidence-dir <new-run-directory> --source-head <bound-source-commit-or-snapshot-id>
```

Run the full CLI suite for each fixed candidate profile. The standalone binaries/profiles remain exploratory (`deployable=false`); results do not imply ARM32 deployability or playback sign-off.
