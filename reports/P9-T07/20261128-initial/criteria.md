# P9-T07 initial functional criteria (frozen before board run)

Date: 2026-11-28. Scope: first real-board functional closure of finite MIC → existing ASR → one Chinese TTS request → physical TX DMA/I²S drain → explicit ASR restart. This is an exploratory functional gate, not a deployment or long-run performance sign-off. ASR optimization remains paused.

## Frozen reference and input profile

- Board/profile identity must be recorded from the actual run. No synthetic MIC or mocked TX result can pass the real-board gate.
- Use the already exercised Navigator finite-capture profile: **224 SG periods × 4,096 48 kHz samples = 917,504 captured samples**. The P6-002 same-capture replay baseline consumed **305,835 16 kHz ASR samples** and emitted exactly one final. Its reference capture SHA-256 is `f82f9c1222a7c79e03a9a8e65e87f8e21550fd51b707cfdcda5f0c786b30a62d`; stimulus WAV SHA-256 is `668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250` (P6-002 manifest). This hash is a comparison identity only: fresh live microphone PCM is expected to differ. When exercising the archived fixed stimulus/replay, require exact hash, sample count, final text, and final sample boundary equality with its paired baseline.
- Run the preselected initial repetition profile: **three finite real MIC sessions and two TTS cycles** (`MIC → TTS → MIC → TTS → MIC`). Every next MIC must be explicitly requested only after READY and capture fresh periods; no auto-reopen and no queuing MIC audio while output is active. This small functional repetition does not establish long-run reliability.
- TTS payload: one accepted, valid Chinese short sentence within the active TTS profile limits (≤200 Unicode scalars; each planned segment ≤40 scalars, ≤256 token IDs, ≤10 s, source PCM ≤2 MiB). Record the exact text and profile/model hashes. No performance threshold is inferred from the existing ASR baseline.

## Pass criteria

1. All three ASR epochs use the same approved finite profile and have new, distinct logical epoch/stream identities. The capture helper may reload its hardware one-shot driver between sessions; log driver session identity separately from the warm ASR process/generation. Record physical period/sample counts, input PCM hash, accepted 16 kHz sample count, result JSONL, and board monotonic event times.
2. Each healthy epoch reaches natural source EOF, M4's normal EOF drain, and **exactly one** `final`. The final's sample count equals the actual accepted sample count and `last_sample_index == samples - 1` for nonempty input. It is emitted after source EOF. No `interrupted`, duplicate final, or stale-generation result is allowed. Empty input is outside this profile. With the known Mandarin WAV played at each `P9_MIC_STARTED` marker, each final must contain non-whitespace speech text; live acoustics have no exact text-equality requirement.
3. Each TTS request is submitted while its finite capture is active and queued without interrupting it. Before TTS initialization/generation is granted, that ASR epoch reports separate evidence for natural source EOF, final handled, stream/model quiescent, no in-flight inference/Custom Op, DMA no longer accessing old buffers, and old queue/leases settled. A single unsubstantiated `idle=true` is insufficient.
4. Exactly two short Chinese requests are accepted (one per cycle), each identity/generation preserved through plan, segment and output records. For each request, a start-ASR request while playback/output is active is rejected as BUSY; no new epoch or microphone-open event may occur as a side effect.
5. Record TTS plan and every generated segment. Each real output submission must report its request and sent frame counts, byte count, DMA terminal result, flags/reason, and successful status. Per-segment accepted/sent counts must reconcile; total physical frames sent must equal total submitted frames. Record zero underruns/errors.
6. Output drain evidence must establish all segments delivered, DMA no longer reading buffers, FIFO empty/final frame observed, output muted or otherwise safely quiescent, and callbacks released; the driver's return plus these facts must show no active output lease. For this initial run freeze the post-final-frame quiet guard at **50 ms minimum** (M11's existing minimum). The second MIC open/start must occur strictly after output quiescence and guard completion.
7. After each drain, explicitly report READY (ASR usable, compute owner NONE, no transition borrow), then accept the explicit next start. The second and third captures must advance past their first full SG period and reach healthy EOF/final/quiescent. This is the recovery proof: a status-only READY without new MIC data and another final does not pass.
8. Event ordering uses the board's `CLOCK_MONOTONIC` domain throughout. Capture artifact identities/hashes, image/DT/module/model/profile identities, command and exit status, board pre/post state, CPU/RSS/PSS/CMA and DMA ledger where available, underruns, and each timed phase. Missing evidence is `NOT_RUN`, not inferred PASS. Mark unsafe, timed-out or faulted resource cleanup as FAIL/FAULT; do not reopen capture or unload resources without the relevant safety proof.

## ASR EOF interpretation

The existing streaming result contract is JSONL with `type`, `epoch`, `generation`, `chunk`, `samples`, `last_sample_index`, `monotonic_us`, and `text`. A healthy finite nonempty input ends in one `type="final"`; `samples` is the cumulative real 16 kHz sample count, and `last_sample_index` is zero-based (`samples - 1`). Partials may continue after input EOF while queued inference drains, so their presence/absence does not define EOF completion. The finite MIC source-close event and the ASR `final` event are distinct; final can occur later. `interrupted` denotes abnormal termination and is not a healthy final. M4's contract also permits one empty final for an empty healthy stream, but this T07 profile excludes empty capture. Existing P6-002 run: source capture 224 periods/917,504 48 kHz samples; 305,835 ASR samples; one final, 16.096 s after source close. That latency is historical evidence, not a newly frozen deadline.

## Required post-run event record

The runner should emit UTF-8 JSON Lines using schema `p9_t07.voice.v1`; every event has `run_id`, `event`, and board `mono_ns`. At minimum include:

- `run_start`: board, run/profile/stimulus IDs and SHA-256s for loaded image/DT, ASR and TTS assets, driver/UAPI, executable and input fixture.
- `asr_start`: epoch/session/stream generation, source=`finite_mic`, periods, samples per period, captured sample count and capture identity.
- `asr_source_eof`: epoch, captured samples and accepted 16 kHz samples. Its event timestamp is the observation record; `mic-N/ingest.log` `MIC_EOF t_ns` is the physical stream boundary used for EOF ordering.
- `asr_final`: epoch, count, cumulative samples, last sample index, text and optionally text hash.
- `asr_quiescent`: epoch plus explicit booleans for stream/model idle, no in-flight inference, DMA safe, queue/lease empty.
- `tts_request`: request ID, generation, exact text and accepted result, timestamped while its ASR capture is active; `tts_plan` must not start until that ASR epoch is naturally complete and quiescent. `request_rejected`: operation=`start_asr`, active output stage, observed BUSY/rejection, and proof no epoch was opened.
- `tts_plan` and one `tts_segment_ready` per segment: sample rate, segment sequence, samples, generated PCM identity/size.
- `tx_result` per actual segment submission: request/segment IDs, write bytes, request/sent frames, DMA result, API result, flags, reason, underrun/error state.
- `playback_drained`: request ID, aggregate submitted/sent frames, DMA no further read, FIFO empty/final frame, output muted, callbacks released.
- `quiet_guard_elapsed`: measured milliseconds; `asr_ready`: mode, compute owner, transition borrow state; then the second `asr_start`, EOF/final/quiescent events and `run_end`.

The checker in `tests/ps_only/voice/verify_navigator_voice.py` consumes this event log and reports missing/contradictory evidence as failure. It does not replace the raw board log, WAV/PCM, manifest, or the P9-T07 report.
