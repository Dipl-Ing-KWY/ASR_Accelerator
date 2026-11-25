#!/usr/bin/env python3
"""Independent black-box acceptance for the M4 stdin streaming launcher."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import signal
import struct
import subprocess
import sys
import threading
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
LOADER = ROOT / "ps/app/runtime/bundle_loader.py"
LOCKED_RESULTS = ROOT / "reports/P2-004/20261125-mic-ps-speech-smoke/raw/results.json"
TIMEOUT_SECONDS = 90.0
EXPECTED_MODES = ("CPU_ONLY", "OFFLINE_FIXED")


class CheckError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckError(message)


class Child:
    """Subprocess with independent line and diagnostic readers."""

    def __init__(self, command: list[str], name: str, log_dir: Path):
        self.command = command
        self.name = name
        self.stdout_path = log_dir / f"{name}.stdout.jsonl"
        self.stderr_path = log_dir / f"{name}.stderr.log"
        self.lines: queue.Queue[bytes | None] = queue.Queue()
        self.stderr_parts: list[bytes] = []
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, bufsize=0, shell=False,
                                     start_new_session=os.name != "nt")
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()
        self.events: list[dict[str, Any]] = []

    def _read_stdout(self) -> None:
        assert self.proc.stdout is not None
        with self.stdout_path.open("wb") as log:
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    break
                log.write(line)
                log.flush()
                self.lines.put(line)
        self.lines.put(None)

    def _read_stderr(self) -> None:
        assert self.proc.stderr is not None
        with self.stderr_path.open("wb") as log:
            while True:
                block = self.proc.stderr.read(4096)
                if not block:
                    break
                log.write(block)
                log.flush()
                self.stderr_parts.append(block)

    def get_event(self, timeout: float) -> dict[str, Any] | None:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            return None
        if line is None:
            return None
        try:
            event = json.loads(line.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise CheckError(f"{self.name}: stdout is not UTF-8 JSONL: {exc}") from exc
        require(isinstance(event, dict), f"{self.name}: JSON line is not an object")
        required = {"type", "epoch", "generation", "chunk", "samples",
                    "last_sample_index", "monotonic_us", "text"}
        require(required <= set(event), f"{self.name}: event misses fields {sorted(required-set(event))}")
        self.events.append(event)
        return event

    def _write_chunks(self, data: bytes, pieces: list[int]) -> None:
        assert self.proc.stdin is not None
        offset = 0
        for size in pieces:
            if offset >= len(data):
                break
            end = min(len(data), offset + size)
            self._write_all(data[offset:end])
            offset = end
        if offset < len(data):
            self._write_all(data[offset:])

    def send_chunks(self, data: bytes, pieces: list[int], timeout: float) -> None:
        errors: list[Exception] = []

        def write() -> None:
            try:
                self._write_chunks(data, pieces)
            except Exception as exc:
                errors.append(exc)

        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        writer.join(timeout)
        if writer.is_alive():
            self.kill_reap()
            writer.join(5)
            raise CheckError(f"{self.name}: blocked input write after {timeout:.1f}s")
        if errors:
            raise CheckError(f"{self.name}: input write failed: {errors[0]}") from errors[0]

    def _write_all(self, data: bytes) -> None:
        assert self.proc.stdin is not None
        view = memoryview(data)
        while view:
            written = self.proc.stdin.write(view)
            if written is None or written <= 0:
                raise CheckError(f"{self.name}: stdin pipe write made no progress")
            view = view[written:]
        self.proc.stdin.flush()

    def close_input(self) -> None:
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()

    def wait(self, timeout: float = TIMEOUT_SECONDS) -> int:
        try:
            rc = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.kill_reap()
            raise CheckError(f"{self.name}: timed out after {timeout:.1f}s")
        self._stdout_thread.join(timeout=5)
        self._stderr_thread.join(timeout=5)
        require(not self._stdout_thread.is_alive() and not self._stderr_thread.is_alive(),
                f"{self.name}: output reader failed to finish")
        return rc

    def kill_reap(self) -> None:
        if self.proc.poll() is None:
            if os.name == "nt":
                taskkill = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/taskkill.exe"
                try:
                    subprocess.run([str(taskkill), "/PID", str(self.proc.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=5, check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
                if self.proc.poll() is None:
                    self.proc.kill()
            else:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        self.close_input()
        self._stdout_thread.join(timeout=5)
        self._stderr_thread.join(timeout=5)

    @property
    def stderr_text(self) -> str:
        return b"".join(self.stderr_parts).decode("utf-8", errors="replace")


def command_for(bundle: Path, manifest_hash: str, mode: str,
                arm_native: Path | None) -> list[str]:
    launcher = [str(arm_native)] if arm_native else [sys.executable, str(LOADER)]
    return [*launcher, "--bundle", str(bundle),
            "--manifest-sha256", manifest_hash, "--mode", mode, "--stdin"]


def event_shape(events: list[dict[str, Any]], sample_count: int, expected_decodes: int,
                expected_text: str, name: str) -> None:
    require(events, f"{name}: no stream events")
    types = [event["type"] for event in events]
    require(all(kind in ("partial", "final") for kind in types),
            f"{name}: unexpected event type {types}")
    finals = [i for i, kind in enumerate(types) if kind == "final"]
    require(len(finals) == 1 and finals[0] == len(events) - 1,
            f"{name}: expected exactly one terminal final event")
    final = events[-1]
    require(final["text"] == expected_text, f"{name}: final transcript mismatch")
    require(final["samples"] == sample_count, f"{name}: final sample count mismatch")
    expected_final_index = sample_count - 1 if sample_count else None
    require(final["last_sample_index"] == expected_final_index,
            f"{name}: final last_sample_index mismatch")
    require(final["chunk"] == expected_decodes,
            f"{name}: final chunk count {final['chunk']} != locked {expected_decodes}")
    previous = 0
    identity = (final["epoch"], final["generation"])
    last_time = -1
    for event in events:
        require(event["epoch"] == identity[0] and event["generation"] == identity[1],
                f"{name}: epoch/generation changed within stream")
        require(type(event["chunk"]) is int and event["chunk"] >= previous,
                f"{name}: chunk sequence regressed")
        previous = event["chunk"]
        require(type(event["samples"]) is int and 0 <= event["samples"] <= sample_count,
                f"{name}: invalid sample metadata")
        expected_last = event["samples"] - 1 if event["samples"] else None
        require(event["last_sample_index"] == expected_last,
                f"{name}: last_sample_index does not match samples")
        require(type(event["monotonic_us"]) is int and event["monotonic_us"] >= last_time,
                f"{name}: monotonic timestamp regressed")
        last_time = event["monotonic_us"]
        require(isinstance(event["text"], str), f"{name}: text is not a string")
    require(identity[0] > 0 and identity[1] > 0, f"{name}: zero stream identity")


def run_positive(mode: str, bundle: Path, manifest_hash: str, speech: Path,
                 result: dict[str, Any], out: Path,
                 arm_native: Path | None, timeout: float) -> dict[str, Any]:
    name = f"{mode.lower()}_sample_{result['sample_index']}_stream"
    data = speech.read_bytes()
    require(len(data) % 4 == 0, f"{name}: f32le input has incomplete sample")
    require(sha256(speech) == result["f32_sha256"], f"{name}: fixture SHA-256 mismatch")
    sample_count = len(data) // 4
    require(sample_count == result["samples"], f"{name}: fixture sample count differs from lock")
    process = Child(command_for(bundle, manifest_hash, mode, arm_native), name, out)
    observed_before_eof: list[int] = []
    try:
        split = min(sample_count, int(2.8 * 16000)) * 4
        # Deliberately split writes at non-sample boundaries; writer remains open while
        # the reader waits for a partial and then a later chunk.
        first_phase_samples = split // 4
        process.send_chunks(data[:split], [1, 4093, 8191, 8193, 12001], timeout)
        # The next decode is reachable inside the final short fixture block.
        # Reading only complete 16 KiB blocks would stall before this event.
        last_full_read_samples = (split // (16 * 1024)) * 4096
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = process.get_event(min(0.25, deadline - time.monotonic()))
            if event and event["type"] == "final":
                raise CheckError(f"{name}: final was published before stdin EOF")
            if (event and event["type"] == "partial" and event["text"]
                    and event["samples"] > last_full_read_samples):
                observed_before_eof.append(event["chunk"])
                break
            if process.proc.poll() is not None:
                raise CheckError(f"{name}: child exited before a nonempty pre-EOF partial")
        require(observed_before_eof, f"{name}: no nonempty partial while stdin remained open")

        # Continue with additional audio while keeping stdin open until a newer chunk
        # has been published. This proves live incremental behavior before EOF.
        process.send_chunks(data[split:], [3, 4097, 16381, 8191, 12289], timeout)
        first_chunk = observed_before_eof[-1]
        later = False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = process.get_event(min(0.25, deadline - time.monotonic()))
            if event and event["type"] == "final":
                raise CheckError(f"{name}: final was published before stdin EOF")
            if (event and event["type"] == "partial" and event["chunk"] > first_chunk
                    and event["samples"] > first_phase_samples):
                later = True
                observed_before_eof.append(event["chunk"])
                break
            if process.proc.poll() is not None:
                raise CheckError(f"{name}: child exited before post-write chunk")
        require(later, f"{name}: no increasing chunk before EOF")
        process.close_input()
        rc = process.wait(timeout)
        # Consume events already buffered by the independent stdout reader.
        while True:
            event = process.get_event(0.05)
            if event is None:
                break
        event_shape(process.events, sample_count, result["decode_steps"], result["text"], name)
        require(rc == 0, f"{name}: child exit status {rc}; stderr: {process.stderr_text}")
        require(not process.stderr_text.strip(), f"{name}: unexpected stderr diagnostic")
        return {"name": name, "mode": mode, "status": "PASS", "exit_status": rc,
                "command": process.command, "input": str(speech), "input_sha256": sha256(speech),
                "samples": sample_count, "events": process.events,
                "pre_eof_chunks": observed_before_eof, "stdout_log": str(process.stdout_path),
                "stderr_log": str(process.stderr_path)}
    except BaseException:
        process.kill_reap()
        raise


def run_negative(mode: str, bundle: Path, manifest_hash: str, kind: str,
                 payload: bytes, out: Path, expect_success: bool,
                 arm_native: Path | None, timeout: float) -> dict[str, Any]:
    name = f"{mode.lower()}_{kind}"
    process = Child(command_for(bundle, manifest_hash, mode, arm_native), name, out)
    try:
        if payload:
            process.send_chunks(payload, [1, 2, 1], timeout)
        process.close_input()
        rc = process.wait(timeout)
        while True:
            event = process.get_event(0.05)
            if event is None:
                break
        if expect_success:
            require(rc == 0, f"{name}: expected success, got {rc}: {process.stderr_text}")
            event_shape(process.events, 0, 0, "", name)
            require(not process.stderr_text.strip(), f"{name}: unexpected stderr")
        else:
            require(rc != 0, f"{name}: malformed input unexpectedly exited 0")
            require(not any(e["type"] == "final" for e in process.events),
                    f"{name}: malformed input published final")
            require(bool(process.stderr_text.strip()), f"{name}: missing stderr diagnostic")
        return {"name": name, "mode": mode, "status": "PASS", "exit_status": rc,
                "command": process.command, "input_bytes": len(payload), "events": process.events,
                "stderr": process.stderr_text, "stdout_log": str(process.stdout_path),
                "stderr_log": str(process.stderr_path)}
    except BaseException:
        process.kill_reap()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staging-run", type=Path, required=True,
                        help="published staging run containing bundle/ and manifest.sha256")
    parser.add_argument("--speech-run", type=Path, required=True,
                        help="directory containing sample-1/2/replay.f32le")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--mode", choices=EXPECTED_MODES,
                        help="run only the selected mode; the default tests both")
    parser.add_argument("--arm-native", type=Path,
                        help="use this native loader executable instead of Python bundle_loader.py")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS,
                        help=f"maximum seconds per streaming phase (default: {TIMEOUT_SECONDS:g})")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    scope = ("M4 stdin streaming, ARM32 native test wrapper, no MIC/DMA/PL" if args.arm_native
             else "M4 stdin streaming, Windows offline bundle, no MIC/DMA/PL")
    evidence: dict[str, Any] = {"scope": scope,
                                "status": "FAIL", "steps": [], "inputs": {}}
    try:
        bundle = (args.staging_run.resolve() / "bundle").resolve(strict=True)
        manifest_file = args.staging_run.resolve() / "manifest.sha256"
        manifest_hash = manifest_file.read_text(encoding="ascii").strip().split()[0].lower()
        require(len(manifest_hash) == 64 and all(c in "0123456789abcdef" for c in manifest_hash),
                "manifest.sha256 is not a lowercase SHA-256 anchor")
        locked = load_json(LOCKED_RESULTS)
        samples = []
        for index, row in enumerate(locked["results"], 1):
            speech = args.speech_run.resolve() / f"sample-{index}" / "replay.f32le"
            samples.append({"sample_index": index, "speech": speech,
                            "f32_sha256": row["f32_sha256"], "samples": row["samples"],
                            "decode_steps": row["replay"]["decode_steps"],
                            "text": row["replay"]["text"]})
        require(len(samples) >= 2, "locked speech baseline must have at least two samples")
        require(bundle.is_dir() and manifest_file.is_file(), "staging-run bundle or anchor is missing")
        evidence["inputs"] = {"bundle": str(bundle), "manifest_sha256": manifest_hash,
                              "speech_run": str(args.speech_run.resolve()),
                              "locked_baseline": str(LOCKED_RESULTS),
                              "locked_baseline_sha256": sha256(LOCKED_RESULTS),
                              "spec": str(ROOT / "docs/spec/implementation/M4_STDIN_STREAMING.md"),
                              "loader": str(LOADER)}
        if args.arm_native:
            native_launcher = args.arm_native.resolve(strict=True)
            require(native_launcher.is_file(), "--arm-native must name a launcher file")
            evidence["inputs"]["arm_native_launcher"] = str(native_launcher)
        else:
            native_launcher = None
        evidence["steps"].append({"name": "anchor", "status": "PASS", "manifest_sha256": manifest_hash})
        modes = (args.mode,) if args.mode else EXPECTED_MODES
        # Each mode gets a real sample; then exercise empty, malformed tail and NaN.
        for mode, sample in zip(EXPECTED_MODES, samples):
            if mode in modes:
                evidence["steps"].append(run_positive(mode, bundle, manifest_hash, sample["speech"],
                                                      sample, out, native_launcher, args.timeout))
        for mode in modes:
            evidence["steps"].append(run_negative(mode, bundle, manifest_hash, "empty_stdin",
                                                  b"", out, True, native_launcher, args.timeout))
            evidence["steps"].append(run_negative(mode, bundle, manifest_hash, "unaligned_tail",
                                                  b"\x00\x00\x80", out, False,
                                                  native_launcher, args.timeout))
            evidence["steps"].append(run_negative(mode, bundle, manifest_hash, "nan_sample",
                                                  struct.pack("<I", 0x7FC00000), out, False,
                                                  native_launcher, args.timeout))
        evidence["status"] = "PASS"
    except BaseException as exc:
        evidence["failure"] = f"{type(exc).__name__}: {exc}"
    finally:
        (out / "results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
    print(f"{evidence['status']} M4 stdin streaming")
    if evidence.get("failure"):
        print(evidence["failure"], file=sys.stderr)
    return 0 if evidence["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
