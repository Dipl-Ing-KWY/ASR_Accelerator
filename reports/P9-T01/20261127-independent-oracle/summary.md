# P9-T01 independent acceptance oracle setup

## Binding

- Specification baseline: `origin/main` commit `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`, specifically `docs/spec/10_TTS_RUNTIME.md`, `docs/TTS_DEVELOPMENT_PLAN.md`, and `docs/verification/TEST_PLAN.md`.
- Workspace HEAD when the oracle was executed: `cf90696c73876d43f8353c0809c93a6776dab7bd` (`codex/ps-serial-prototype`). The oracle files were uncommitted; `snapshot.sha256` binds the exact verifier inputs.
- Environment / working directory: Windows PowerShell, Python 3.11.5, `D:\Github_Project\ASR_Accelerator`.
- TTS implementation binding: **NOT_RUN**. TTS source files and exploratory host profiles appeared after the initial oracle setup, but no runnable `tts_demo` binary or deployable frozen profile was bound. The owner reports the current source snapshot is not eligible for binding because the AISHELL3 base lexicon fails strict OOV handling; repair is pending.

## Acceptance status

| Area | Status | Evidence / remaining work |
|---|---|---|
| Independent oracle self-check | PASS | Six oracle unit tests; complete output in `unittest.log`. |
| T-TTS-01 source/asset identity and initialization cleanup | PARTIAL: source/profile assets PASS; initialization cleanup NOT_RUN | Both staged host candidate profiles bind to `candidate_sources.json` and all six required assets each pass independent SHA-256 checks. Both remain `deployable=false`. No executable was available to exercise initialization cleanup/fault injection. |
| T-TTS-02 UTF-8/scalar/segment/token and Chinese frontend | PARTIAL: oracle ready; implementation NOT_RUN | Raw malformed UTF-8, empty, NUL, control, 200/201 scalar, 40/41 scalar and 256/257 actual-ID cases are represented. Model-specific frontend token IDs, actual OOV outcome and spoken output await a fixed profile. |
| T-TTS-03 PC synthesis, WAV format, Chinese reading, ownership | NOT_RUN | Independent WAV checker is ready. No generated segment WAVs or audio owner to inspect. Human preannotations are in `fixtures/pronunciation_annotations.json`; mixed Latin reading policy remains TBD-TTS-01. |
| T-TTS-05 host engine lifecycle subitems | NOT_RUN | No engine/mock interface or binary. M9 control and real playback ACK remain outside T01 sign-off. |
| T-TTS-06 host PCM capacity subitems | NOT_RUN | No engine/PCM outputs to measure. Full request-plan preflight and zero-side-effect checks are specified. |
| ARM32, playback hardware, latency/memory gates | BLOCKED / NOT_RUN | Not exercised by this PC-only oracle setup; no evidence is claimed. |

## Independent criteria established

- Decode raw input bytes with strict UTF-8; reject empty text, Unicode `Cc` control characters, NUL, malformed/overlong UTF-8 and surrogate encodings.
- Enforce 1024 encoded bytes and 200 Unicode scalar request bounds; enforce 40 scalar and 256 actual fixed-profile frontend IDs for each planned segment. A 1024-byte positive boundary cannot coexist with the 200-scalar limit for valid UTF-8, so it remains a defensive ingestion guard rather than an invented positive text case.
- Require a complete, ordered plan with each segment's actual `token_ids`; whole-plan frontend rejection must occur before request-scoped ONNX Run. Any negative test claiming this must include an independent Run counter delta of zero, no plan/segment/final event, and no output directory/WAV.
- Check each output WAV independently for decodability, mono channel count, positive/native sample rate, nonzero frames, consistent payload/frame count, finite in-range decoded samples, expected filename, event order, and metadata duration/frame agreement. PCM bitwise identity is not an oracle.
- Preserve human annotations for number/date/unit, polyphone, mixed-script and rare-character cases. Model-specific unsupported/OOV behavior and exact Latin pronunciation remain profile-dependent; unsupported input must fail before ONNX Run without dropping or substituting text.

## Actual command

```powershell
python -m unittest discover -s tests/ps_only/tts -p "test_*.py" -v
```

Result: exit code 0; 12 tests passed, including profile/source/asset identity, tamper rejection, ordered JSONL, and WAV checks. Full stdout/stderr is retained in `unittest.log`. Snapshot hashes in `snapshot.sha256` bind the final verifier files and manifests.

## Next binding

The implementation CLI contract communicated by the owner is:

```text
tts_demo --profile <absolute manifest> --text-file <raw UTF-8 file> --output <new output directory>
```

Expected JSONL basics: `plan` with ordered segment text, normalized text and actual token IDs; one `segment` event per WAV; one `final` or a stable `error`. The CLI is one request per process and exposes request-scoped `generate_calls`; negative acceptance requires zero calls and no plan/segment/final or output directory. Map this to zero ONNX Run only after the bound source audit confirms the frontend-only planning path does not invoke Run and Generate is the sole inference entry. The CLI/profile/binary and their hashes must be frozen together before formal implementation execution.
