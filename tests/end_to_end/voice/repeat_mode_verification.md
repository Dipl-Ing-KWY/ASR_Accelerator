# Voice repeat mode independent verification

Oracle source: docs/spec/09B_SPEECH_MODE_CONTROL.md §7.1 and M09V-TM-004/005. This is a directed verification plan for the validation profile. It does not claim the demo or deployment gate passed.

## Frozen directed cases

| ID | Stimulus | Required observation | Failure |
| --- | --- | --- | --- |
| REP-MODE-01 | Start from v2 READY and select ASR | set_mode reply confirms ASR and LISTENING; a speech utterance creates exactly one nonempty asr_final; no TTS request or TX start occurs | Missing/duplicate final, TTS output, or stale state |
| REP-MODE-02 | Select TTS, submit one UI text | Input capture stops before synthesis; accepted request reaches PLAYING then DRAINING; tts_end reports COMPLETED, resources_safe=true, partial_played=false, positive confirmed frames; no MIC START precedes completion of the output driver's drain/guard | Any capture/TX overlap or unproven successful terminal |
| REP-MODE-03 | Select repeat; say one short phrase followed by silence | Each admitted sample is fed once on the same ASR stream. Newly observed quiet PCM confirms the monotonic 3.000 s interval from the last detected voiced bin. One nonempty final triggers one automatic TX | Early or unobserved quiet decision, duplicate echo, or unhealthy final spoken |
| REP-MODE-04 | Repeat the utterance with final voice onset at offsets 0, 470, 950 and 4070 in each 4096-sample DMA period | Period remainder after VAD onset is fed exactly once; no captured sample range is skipped or duplicated; final text retains the onset and ending token | PCM gap or overlap at frame/window boundary |
| REP-MODE-05 | For the same phrase, compare repeat and TTS input/output waveforms at speaker levels 0, 50, 100 | Input bins are ADC-derived signed-int16 min/max. Output bins are from attenuated PCM submitted to TX. Level 0 outputs zero; level 50 scales level-100 samples by 0.5 before quantization; level 100 preserves current 0.25 full-scale ceiling | Wrong signal source, clipping above 0.25 full scale, or no gain scaling |
| REP-MODE-06 | Change mic sensitivity from 0 through 100 with fixed below/above-threshold tones | The documented monotonic threshold mapping is applied on the next analyzed 10 ms frame; no samples are discarded when the slider changes | Nonmonotonic threshold, old snapshot accepted, or gap |
| REP-MODE-07 | Saturate waveform and state telemetry while issuing status and observing final/tts_end | Wave bins are latest-only and each channel sequence increases; status/replies and terminal frames remain deliverable; no waveform delays TTS release or permits capture during active TX | Dropped control/terminal, repeated sequence, or stale waveform presented as current |
| REP-MODE-08 | In repeat, force empty ASR final, ASR timeout, module load failure, TX failure, and switch mode during a finite RX window | Empty final is not spoken; unknown RX/TX safety enters FAULT; no model/driver is unloaded without stop proof; mode switch finishes the current safe window, drops its stale text, and changes mode | Empty/partial final reaches TTS, success reported without resource proof, or old-mode text leaks |
| REP-MODE-09 | Run two consecutive repeats and then switch to ASR | First tts_end proves physical full-frame drain/mute/guard before the next RX START; second utterance returns one fresh epoch/final; new instance resets both waveform sequence oracles | Next capture begins before TX quiescence, or stale epoch/bins leak |

For REP-MODE-03/04 the input source is identified by monotonically increasing captured sample indices across short-window events. The one-shot driver takes two 4096-sample periods (170.667 ms) per window and is reloaded after safe EOF. Record the last voiced and current quiet observation times on the board clock, the quiet sample count, and the stop/rearm gaps. The gaps are unobserved audio. Report recognition and synthesis latency separately from the decision delay.

For REP-MODE-02/09, ASR decode ownership and TTS generation ownership must never overlap. Measure per utterance event order, not just UI states. PLAYING is not a drain proof. The next actual microphone START must follow successful TX completion, DMA final frame, codec mute, and the board guard.

## Snapshot and execution record

The working tree is under concurrent implementation, so no immutable snapshot ID is approved by this plan. Before signing a run, copy the exact changed sources and specs to the task run, record a SHA-256 manifest, and verify the same hashes immediately before and after each test. Run host directed cases first, then ARM user-space/service tests, then the existing independent E-tag board profile. Preserve raw PCM, service stderr/stdout, UART wire log, test stimulus hashes, actual output-frame result, and cleanup evidence under the same report run.

Current status: **NOT_RUN**. The active test record must list an exact executable command and exit code for each case above. Physical COM3/COM4 testing is owned by the parent integration agent.
