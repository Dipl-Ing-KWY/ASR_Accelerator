#!/usr/bin/env python3
"""Run one explicit Stage A board command using the PC console receiver."""

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts/host"))
from serial_app import ConsoleDemo, open_console


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--board-command", required=True, help="explicitly selected Stage A shell command")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--speaker-wav", type=Path, required=True)
    args = parser.parse_args()
    import winsound

    stimulus = str(args.speaker_wav.resolve(strict=True))
    args.output.mkdir()
    start = time.monotonic()
    cue = False
    play_until = None
    received_final = None
    raw = bytearray()
    trailer = re.compile(rb"(?m)^P8_COMMAND_EXIT=(\d+)\r?$")

    with open_console(args.port, 115200) as uart:
        demo = ConsoleDemo(uart)
        try:
            demo.command(":arm")
            demo.command(":send " + args.board_command + "; printf '\\nP8_COMMAND_EXIT=%s\\n' \"$?\"")
            with (args.output / "console.bin").open("xb") as evidence:
                while time.monotonic() - start < 180:
                    data = uart.read(4096)
                    if data:
                        evidence.write(data)
                        evidence.flush()
                        raw.extend(data)
                        demo.receive(data)
                    now = time.monotonic()
                    if not cue and re.search(rb"(?m)^P8_AUDIO_START\r?$", raw):
                        cue = True
                        winsound.PlaySound(stimulus,
                                          winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
                        play_until = now + 19.2
                        print(f"PC stimulus start at {now - start:.3f} s", flush=True)
                    if play_until is not None and now >= play_until:
                        winsound.PlaySound(None, 0)
                        play_until = None
                    if received_final is None and demo.run.final:
                        received_final = now - start
                    demo.show_completed_tasks()
                    match = trailer.search(raw)
                    if match:
                        break
                else:
                    raise RuntimeError("board command did not finish before the collection deadline")

            if match.group(1) != b"0" or b"\nP8_UART_BOARD_PASS\r\n" not in raw:
                raise RuntimeError("board command or its evidence gate failed")
            if not cue or received_final is None or demo.run.invalid_lines or not demo.run.final.text.strip():
                raise RuntimeError("missing stimulus or usable final, or invalid UART frames")
            print(f"PC final at {received_final:.3f} s", flush=True)
            # An operator can compare the saved bytes with the board tee/replay before requesting summary.
            demo.command(":save " + str(args.output / "received-final.txt"))
        finally:
            if play_until is not None:
                winsound.PlaySound(None, 0)
            demo.close()


if __name__ == "__main__":
    raise SystemExit(main())
