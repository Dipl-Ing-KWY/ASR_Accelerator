"""T-SER-01/02 host fixtures for the passive M4 console receiver."""

import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scripts.host.serial_app import ConsoleDemo, DemoRun, LineFramer, parse_m4_line


ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).with_name("fixtures")
LINES = (FIXTURES / "console_demo.synthetic.jsonl").read_bytes().splitlines()
EXPECTED_PARTIALS = ("这并不是告别", "这并不是告别这是一个篇章")
FRAME_LIMIT = 16 * 1024


def receive_lines(run, framer, chunks):
    notices = []
    for chunk in chunks:
        for frame in framer.feed(chunk):
            notices.extend(run.receive(frame))
    return notices


class ConsoleDemoTests(unittest.TestCase):
    def test_t_ser_01_source_text_matches_locked_benchmark(self):
        manifest = json.loads((FIXTURES / "console_demo.manifest.json").read_bytes())
        self.assertEqual(manifest["kind"], "synthetic_serial_replay")
        self.assertIs(manifest["deployable"], False)
        baseline = (ROOT / manifest["source"]).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(baseline).hexdigest(), manifest["source_sha256_lf"])
        utterances = [json.loads(line) for line in baseline.splitlines()]
        matching = [item for item in utterances if item["type"] == "utterance" and
                    (item["id"], item["repeat"]) == (manifest["utterance_id"], manifest["repeat"])]
        self.assertEqual(len(matching), 1)
        expected = matching[0]

        run = DemoRun()
        framer = LineFramer(limit=FRAME_LIMIT)
        chunks = [b"[ 10.002] audio start\r\n" + LINES[0] + b"\r\n"]
        receive_lines(run, framer, chunks)
        self.assertEqual(run.partial.text, EXPECTED_PARTIALS[0])
        receive_lines(run, framer, [b"root@navigator:~# foreground-demo\n", LINES[1] + b"\n"])
        self.assertEqual(run.partial.text, EXPECTED_PARTIALS[1])
        self.assertIsNone(run.final)
        receive_lines(run, framer, [LINES[2] + b"\n"])
        self.assertEqual(run.final.text, expected["transcript"])
        self.assertEqual((run.final.samples, run.final.chunk),
                         (expected["samples"], expected["decode_calls"]))
        displayed_partial = run.partial
        receive_lines(run, framer, [LINES[3] + b"\r\n", b"root@navigator:~#\n"])
        self.assertEqual(run.final.text, expected["transcript"])
        self.assertEqual(run.partial, displayed_partial)

    def test_t_ser_01_reports_damaged_or_incomplete_final(self):
        run = DemoRun()
        framer = LineFramer(limit=FRAME_LIMIT)
        damaged = LINES[2].replace(b'"text":', b'"text" [ 10.77] console noise:')
        self.assertTrue(receive_lines(run, framer, [LINES[0] + b"\n", damaged + b"\n"]))
        self.assertIsNone(run.final)
        self.assertEqual(receive_lines(run, framer, [LINES[2], b""]), [])
        notices = []
        for frame in framer.finish():
            notices.extend(run.receive(frame))
        self.assertTrue(notices)
        self.assertIsNone(run.final)

    def test_t_ser_01_arm_discards_a_frame_that_started_in_the_previous_run(self):
        stale = LINES[2]
        for split in (1, len(stale) - 1, len(stale)):
            with self.subTest(split=split):
                demo = ConsoleDemo()
                try:
                    out = io.StringIO()
                    with redirect_stdout(out):
                        demo.arm()
                        previous = demo.run.run_id
                        demo.receive(stale[:split])
                        demo.arm()
                        self.assertNotEqual(demo.run.run_id, previous)
                        demo.receive(stale[split:] + b"\r\n" + LINES[0] + b"\n")
                    self.assertIsNone(demo.run.final)
                    self.assertNotIn("Final [", out.getvalue())
                    self.assertEqual(demo.run.partial.text, EXPECTED_PARTIALS[0])
                finally:
                    demo.close()

    def test_t_ser_02_any_single_split_and_timeout_preserve_utf8(self):
        payload = LINES[1] + b"\r\n"
        for cut in range(len(payload)):
            with self.subTest(split_byte=cut):
                framer = LineFramer(limit=FRAME_LIMIT)
                self.assertEqual(list(framer.feed(payload[:cut])), [])
                self.assertEqual(list(framer.feed(b"")), [])
                frames = list(framer.feed(payload[cut:]))
                self.assertEqual(len(frames), 1)
                self.assertIsNone(frames[0].error)
                self.assertEqual(frames[0].data, LINES[1])
                result = parse_m4_line(frames[0].data)
                self.assertEqual((result.kind, result.text, result.epoch, result.generation,
                                  result.chunk, result.samples),
                                 ("partial", EXPECTED_PARTIALS[1], 1, 1, 8, 80000))

    def test_t_ser_02_multiple_frames_and_included_line_terminator_limit(self):
        framer = LineFramer(limit=FRAME_LIMIT)
        at_lf_limit = b"a" * (FRAME_LIMIT - 1)
        at_crlf_limit = b"b" * (FRAME_LIMIT - 2)
        extra_lf_byte = at_lf_limit + b"z"
        frames = list(framer.feed(at_lf_limit + b"\n" + at_crlf_limit + b"\r\n"))
        self.assertEqual([(frame.data, frame.error) for frame in frames],
                         [(at_lf_limit, None), (at_crlf_limit, None)])

        frames = list(framer.feed(extra_lf_byte))
        frames += list(framer.feed(b""))
        frames += list(framer.feed(b"trailing oversize bytes\r\n" + LINES[0] + b"\n"))
        self.assertEqual(len(frames), 2)
        self.assertIsNone(frames[0].data)
        self.assertTrue(frames[0].error)
        self.assertEqual((frames[1].data, frames[1].error), (LINES[0], None))

        over_by_cr = at_lf_limit + b"\r\n"
        frames = list(framer.feed(over_by_cr + LINES[1] + b"\r\n"))
        self.assertEqual(len(frames), 2)
        self.assertTrue(frames[0].error)
        self.assertEqual(frames[1].data, LINES[1])
        self.assertEqual(list(framer.finish()), [])

    def test_t_ser_02_negative_results_do_not_turn_into_messages(self):
        self.assertIsNone(parse_m4_line(b"[ 25.551] kernel diagnostic"))
        self.assertIsNone(parse_m4_line(b"root@navigator:~#"))
        template = json.loads(LINES[0])
        invalid_objects = [
            {**template, "type": "start"},
            {**template, "type": "final", "text": None},
            {**template, "generation": True},
            {**template, "chunk": -1},
            {**template, "samples": 0.25},
            {**template, "v": 0},
            {"v": 1, "type": "final", "instance": "serial-control", "session": "s1", "text": "wrong mode"},
        ]
        invalid_wire = [
            b'{"type":"final","text":"\xff"}',
            b'{"type":"final"',
            LINES[0] + b' {"type":"final"}',
            LINES[0].replace(b'"samples":32000', b'"samples":NaN'),
            LINES[0].replace(b'"epoch":1', b'"epoch":1,"ep\\u006fch":2'),
        ]
        for data in invalid_wire + [json.dumps(row).encode() for row in invalid_objects]:
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    parse_m4_line(data)

    @unittest.skipUnless(os.name == "posix" and importlib.util.find_spec("serial") is not None,
                         "PTY integration requires POSIX and pySerial")
    def test_t_ser_01_pty_transmits_only_explicit_manual_command(self):
        import select

        transcript = json.loads(LINES[2])["text"].encode("utf-8")
        captured = bytearray()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "transcript.txt"
            master, slave = os.openpty()
            app = ROOT / "scripts/host/serial_app.py"
            process = None
            try:
                process = subprocess.Popen([sys.executable, "-u", str(app), "--port", os.ttyname(slave)],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"})
                def wait_for_output(marker):
                    until = time.monotonic() + 5
                    while marker not in captured:
                        delay = max(0, until - time.monotonic())
                        if not select.select([process.stdout], [], [], delay)[0]:
                            self.fail(f"Timed out waiting for {marker!r}. Output: {captured!r}")
                        output = os.read(process.stdout.fileno(), 8192)
                        if not output:
                            self.fail(f"Receiver exited before {marker!r}. Output: {captured!r}")
                        captured.extend(output)

                def command(text):
                    process.stdin.write(text.encode("utf-8") + b"\n")
                    process.stdin.flush()

                wait_for_output(b"Connected to")
                self.assertFalse(select.select([master], [], [], 0.2)[0], "opening ran a shell command")
                command(":arm")
                wait_for_output(b"Armed run")
                command(":send manual-demo-fixture")
                self.assertTrue(select.select([master], [], [], 5)[0], "manual command was not sent")
                self.assertEqual(os.read(master, 4096), b"manual-demo-fixture\r")

                os.write(master, b"[ 12.0] diagnostic\r\n" + LINES[0] + b"\n")
                wait_for_output(b"Partial:")
                os.write(master, LINES[2] + b"\r\n")
                wait_for_output(b"Verify the full text")
                self.assertIn(transcript, captured)
                until = time.monotonic() + 0.25
                while time.monotonic() < until:
                    ready, _, _ = select.select([master, process.stdout], [], [],
                                                max(0, until - time.monotonic()))
                    self.assertNotIn(master, ready, "transcript caused a shell write")
                    if process.stdout in ready:
                        output = os.read(process.stdout.fileno(), 8192)
                        self.assertTrue(output, "receiver stopped before local confirmation")
                        captured.extend(output)
                self.assertFalse(target.exists())
                self.assertNotIn(b"Summary stub", captured)

                command(":summary")
                wait_for_output(b"Summary stub")
                command(f":save {target}")
                wait_for_output(b"Saved final")
                self.assertEqual(target.read_bytes(), transcript)
                self.assertFalse(select.select([master], [], [], 0.2)[0],
                                 "summary or save sent bytes to the shell")
                command(":quit")
                self.assertEqual(process.wait(timeout=5), 0)
                self.assertFalse(select.select([master], [], [], 0)[0], "quit sent bytes to the shell")
            finally:
                if process is not None:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    process.stdin.close()
                    process.stdout.close()
                os.close(master)
                os.close(slave)


if __name__ == "__main__":
    unittest.main()
