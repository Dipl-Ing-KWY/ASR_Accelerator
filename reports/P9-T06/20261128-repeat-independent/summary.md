# P9-T06 unified voice workbench independent check

This record applies only to the Windows host client/UI and its unit suite. It does not sign the Linux board service, microphone stream, half-duplex ownership, or physical UART.

The source oracle is docs/spec/09B_SPEECH_MODE_CONTROL.md §7.1. Directed integration cases and failure oracles are frozen in tests/end_to_end/voice/repeat_mode_verification.md. The verified host inputs and spec are bound in host-snapshot.sha256.

| Check | Command | Result |
| --- | --- | --- |
| Voice session and serial-app unit suite | PYTHONPATH=scripts/host; python -m unittest discover -s tests/ps_only/serial_app -p test_*.py | exit 0; 31 tests, 30 passed, 1 skipped |
| Python bytecode compilation | python -m compileall -q scripts/host/serial_gui.py scripts/host/serial_voice.py | exit 0 |
| CLI mode flags | python scripts/host/serial_app.py --help | exit 0; exposes TTS workbench and auto-connect options |
| Working-tree whitespace check | git diff --check | exit 0 |

The suite exercises capability-gated ASR/TTS/repeat mode selection, confirmed mode/audio-control replies, ASR final text, signed waveform bounds and per-channel sequence checks, stale-instance reset, and automatic repeat TTS events.

The newly added POSIX OutputQueue telemetry regression at tests/ps_only/serial_app/test_telemetry_queue.cc has not been compiled or run in this Windows environment. Board integration verification remains NOT_RUN by this independent host check. The active implementation snapshot was changing while the integration work proceeded, so no board binary hash is approved here.
