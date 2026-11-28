"""Measure isolated cold and warm TTS requests on the current Linux target."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import resource
import subprocess
import time


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def memory(path, keys):
    try:
        lines = path.read_text(encoding="ascii").splitlines()
        return {name: int(value.split()[0]) for line in lines if ":" in line
                for name, value in [line.split(":", 1)] if name in keys}
    except (OSError, ValueError):
        return {}


def measure(binary, profile, fixture, folder, repeat, timeout):
    folder.mkdir()
    command = [str(binary), "--profile", str(profile), "--text-file", str(fixture),
               "--output", str(folder / "audio"), "--repeat", str(repeat)]
    start = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    stdout = folder / "tts.jsonl"
    samples = folder / "memory.jsonl"
    expired = False
    with stdout.open("wb") as events, (folder / "stderr.log").open("wb") as diagnostics, \
            samples.open("w", encoding="utf-8") as readings:
        proc = subprocess.Popen(command, stdout=events, stderr=diagnostics)
        proc_root = Path(f"/proc/{proc.pid}")
        while proc.poll() is None:
            elapsed = time.monotonic() - start
            values = memory(proc_root / "status", {"VmRSS", "VmHWM", "Threads"})
            values.update(memory(proc_root / "smaps_rollup", {"Pss"}))
            values.update(memory(Path("/proc/meminfo"), {"MemAvailable", "CmaFree"}))
            readings.write(json.dumps({"elapsed_s": elapsed, **values}) + "\n")
            if elapsed >= timeout:
                # This process owns only isolated CPU TTS and WAV output.
                expired = True
                proc.kill()
                break
            time.sleep(0.05)
        exit_code = proc.wait()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = {
        "command": command, "exit_code": exit_code, "timed_out": expired,
        "profile_sha256": digest(profile), "fixture_sha256": digest(fixture),
        "wall_s": time.monotonic() - start,
        "cpu_user_s": after.ru_utime - before.ru_utime,
        "cpu_system_s": after.ru_stime - before.ru_stime,
        "requests": [],
    }
    if exit_code != 0:
        return result
    requests = {}
    for line in stdout.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        current = requests.setdefault(event["generation"], {"segments": []})
        if event["event"] == "plan":
            current["init_ms"] = event["init_ms"]
            current["plan_ms"] = event["plan_ms"]
        elif event["event"] == "segment":
            current["segments"].append({
                **event, "rtf": event["generation_ms"] / event["duration_ms"],
            })
        elif event["event"] == "final":
            current["final"] = event
    if len(requests) != repeat or any(
        not req.get("segments") or "final" not in req or "init_ms" not in req or
        len(req["segments"]) != req["final"]["published_segments"] for req in requests.values()
    ):
        raise ValueError("unexpected request events in " + str(stdout))
    result["requests"] = list(requests.values())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--profile", type=Path, action="append", required=True)
    parser.add_argument("--text", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    if platform.system() != "Linux" or not 2 <= args.repeat <= 100 or args.timeout <= 0:
        parser.error("requires Linux, 2–100 repetitions, and a positive timeout")
    binary = args.binary.resolve(strict=True)
    profiles = [p.resolve(strict=True) for p in args.profile]
    fixtures = [p.resolve(strict=True) for p in args.text]
    args.output.mkdir()
    identity = {"deployable": False, "machine": platform.machine(), "kernel": platform.release(),
                "binary_sha256": digest(binary), "repeat": args.repeat,
                "note": "isolated TTS CPU process, no ASR residency or device playback"}
    (args.output / "identity.json").write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    passed = True
    with (args.output / "measurements.jsonl").open("w", encoding="utf-8") as output:
        for i, profile in enumerate(profiles):
            for j, fixture in enumerate(fixtures):
                result = measure(binary, profile, fixture, args.output / f"{i:02}-{j:02}",
                                 args.repeat, args.timeout)
                output.write(json.dumps(result) + "\n")
                output.flush()
                passed &= result["exit_code"] == 0
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
