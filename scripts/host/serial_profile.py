"""Performance summaries for existing board logs and PC serial observations."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re


MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024
MAX_METRICS = 20000
NS_PER_SECOND = 1_000_000_000
MAX_NS = (1 << 64) - 1
RAW_MARKER = re.compile(r"(?:^|\s)(ASR_HYBRID_OP_PROFILE|ASR_HYBRID_HAL_PROFILE|"
                        r"ASR_HYBRID PROFILE|ASR_PROFILE|MIC_PROFILE)\s")


@dataclass(frozen=True)
class Metric:
    group: str
    name: str
    count: int
    total_ns: int
    p95_ns: int
    max_ns: int
    cpu_ns: int | None = None

    @property
    def mean_ns(self):
        return self.total_ns / self.count


@dataclass(frozen=True)
class Report:
    source: str
    rows: tuple[Metric, ...]
    audio_ns: int = 0
    service_ns: int = 0
    ignored: int = 0

    @property
    def rtf(self):
        return self.service_ns / self.audio_ns if self.audio_ns else None


def _uint(value):
    if type(value) is not int or not 0 <= value <= MAX_NS:
        raise ValueError("out-of-range integer")
    return value


def _interval(begin, end):
    return _uint(_uint(end) - _uint(begin))


def _metric(group, name, observations):
    values = sorted(elapsed for elapsed, _cpu in observations)
    ranks = (95 * len(values) + 99) // 100
    cpu = [time for _elapsed, time in observations if time is not None]
    return Metric(group, name, len(values), sum(values), values[ranks - 1],
                  values[-1], sum(cpu) if cpu else None)


class _Metrics:
    def __init__(self):
        self.values = defaultdict(list)
        self.audio_ns = 0
        self.service_ns = 0
        self.ignored = 0

    def add(self, group, name, elapsed, cpu=None):
        self.add_many(((group, name, elapsed, cpu),))

    def add_many(self, entries):
        observations = []
        for group, name, elapsed, cpu in entries:
            if not isinstance(name, str) or not name or len(name) > 512 or not name.isprintable():
                raise ValueError("invalid metric name")
            observations.append(((group, name), (_uint(elapsed), None if cpu is None else _uint(cpu))))
        new_keys = {key for key, _ in observations if key not in self.values}
        if len(self.values) + len(new_keys) > MAX_METRICS:
            raise ValueError("too many metric groups")
        for key, observation in observations:
            self.values[key].append(observation)

    def report(self, source):
        rows = tuple(_metric(*key, values) for key, values in sorted(self.values.items()))
        return Report(source, rows, self.audio_ns, self.service_ns, self.ignored)


def _fields(line, marker):
    fields = {}
    for item in line[marker.end():].split():
        key, separator, value = item.partition("=")
        if not separator or not value or key in fields:
            raise ValueError("invalid profiling field")
        fields[key] = value
    return fields


def _raw(line, marker, metrics):
    fields = _fields(line, marker)
    def field_ns(key):
        value = fields[key]
        if not value.isascii() or not value.isdecimal() or len(value) > 20:
            raise ValueError("invalid profile timestamp")
        return _uint(int(value))

    tag = marker[1]
    if tag == "ASR_PROFILE":
        metrics.add("M4", fields["stage"], _interval(field_ns("start_ns"), field_ns("end_ns")),
                    field_ns("cpu_ns"))
    elif tag == "MIC_PROFILE":
        times = [field_ns(key) for key in
                 ("read_start_ns", "frontend_start_ns", "pipe_start_ns", "pipe_done_ns")]
        intervals = [_interval(first, second) for first, second in zip(times, times[1:])]
        metrics.add_many(("MIC", name, duration, None) for name, duration in
                         zip(("read", "frontend", "pipe_write"), intervals))
    else:
        group = {"ASR_HYBRID_OP_PROFILE": "Custom Op", "ASR_HYBRID_HAL_PROFILE": "HAL",
                 "ASR_HYBRID PROFILE": "M5"}[tag]
        durations = {key[:-3]: field_ns(key) for key in fields
                     if key.endswith("_ns") and key not in ("start_ns", "end_ns")}
        if group == "M5":
            durations["wall"] = _interval(field_ns("start_ns"), field_ns("end_ns"))
        elif "total" not in durations:
            raise ValueError("missing invocation duration")
        metrics.add_many((group, name, duration, None) for name, duration in durations.items())


def _benchmark(item, metrics):
    kind = item["type"]
    if kind == "utterance":
        samples = _uint(item["samples"])
        rate = _uint(item["sample_rate_hz"])
        if not rate:
            raise ValueError("zero sample rate")
        service = _uint(item["service_ns"])
        metrics.add("基准", "service", service)
        metrics.audio_ns += samples * NS_PER_SECOND // rate
        metrics.service_ns += service
    elif kind == "chunk":
        phase = item["phase"]
        if phase not in ("input", "flush"):
            raise ValueError("unknown benchmark chunk phase")
        metrics.add("基准", f"chunk/{phase}", _interval(item["begin_ns"], item["end_ns"]))
    elif kind == "meta":
        metrics.add("基准", "init", item["init_ns"])
    else:
        raise ValueError("not a benchmark record")


def _trace(document, metrics):
    if isinstance(document, dict):
        document = document.get("traceEvents")
    if not isinstance(document, list):
        raise ValueError("无法识别 ORT trace。")
    for event in document:
        if (not isinstance(event, dict) or event.get("cat") != "Node" or event.get("ph") != "X" or
                not isinstance(event.get("name"), str) or not event["name"].endswith("_kernel_time")):
            continue
        try:
            duration = event["dur"]
            if type(duration) not in (int, float) or duration < 0:
                raise ValueError("invalid trace duration")
            if isinstance(duration, float) and not math.isfinite(duration):
                raise ValueError("nonfinite trace duration")
            ns = _uint(round(duration * 1000))
            args = event["args"]
            provider, operation = args["provider"], args["op_name"]
            if not isinstance(provider, str) or not isinstance(operation, str) or not provider or not operation:
                raise ValueError("invalid ORT identity")
            metrics.add_many((("ORT 算子", f"{provider} / {operation}", ns, None),
                              ("ORT 节点", f"{provider} / {event['name']}", ns, None)))
        except (OverflowError, TypeError, KeyError, ValueError):
            metrics.ignored += 1


def _read_log(stream, metrics):
    bytes_read = 0
    while raw := stream.readline(MAX_LINE_BYTES + 1):
        bytes_read += len(raw)
        if bytes_read > MAX_FILE_BYTES:
            raise ValueError("Profile 文件超过 64 MiB。")
        if len(raw) > MAX_LINE_BYTES:
            metrics.ignored += 1
            while raw and not raw.endswith(b"\n"):
                raw = stream.readline(MAX_LINE_BYTES + 1)
                bytes_read += len(raw)
                if bytes_read > MAX_FILE_BYTES:
                    raise ValueError("Profile 文件超过 64 MiB。")
            continue
        if not raw.strip():
            continue
        try:
            line = raw.decode("utf-8")
            if line.lstrip().startswith("{"):
                _benchmark(json.loads(line), metrics)
            elif marker := RAW_MARKER.search(line):
                _raw(line, marker, metrics)
            else:
                metrics.ignored += 1
        except (TypeError, ValueError, KeyError, RecursionError):
            metrics.ignored += 1


def load_profile(path: Path) -> Report:
    path = Path(path)
    if not path.is_file():
        raise ValueError("请选择普通 Profile 文件。")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Profile 文件超过 64 MiB。")
    metrics = _Metrics()
    with path.open("rb") as stream:
        prefix = stream.read(256).lstrip()
        stream.seek(0)
        trace_array = prefix.startswith(b"[") and prefix[1:].lstrip().startswith((b"{", b"]"))
        if trace_array or (path.suffix.lower() == ".json" and prefix.startswith(b"{")):
            data = stream.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ValueError("Profile 文件超过 64 MiB。")
            try:
                _trace(json.loads(data), metrics)
            except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
                raise ValueError("ORT trace JSON 无法解析。") from exc
        else:
            _read_log(stream, metrics)
    if not metrics.values:
        raise ValueError("未找到受支持的性能记录。")
    return metrics.report(str(path))


class LinkProfile:
    """PC monotonic observations scoped to one connection."""

    def __init__(self):
        self._observations = defaultdict(lambda: deque(maxlen=128))
        self._start = None
        self._stop = None
        self._seen = set()
        self.revision = 0

    def reset_run(self):
        self._start = self._stop = None
        self._seen.clear()

    def start(self, now):
        self.reset_run()
        self._start = now

    def stop(self, now):
        if self._start is not None and self._stop is None:
            self._stop = now

    def observe(self, name, begin, end):
        if begin is None or end < begin:
            return
        self._observations[name].append((round((end - begin) * NS_PER_SECOND), None))
        self.revision += 1

    def milestone(self, name, now):
        if self._start is None or name in self._seen:
            return
        self._seen.add(name)
        self.observe(name, self._start, now)
        if name == "开始 → 成功终态" and self._stop is not None:
            self.observe("停止请求 → 成功终态", self._stop, now)

    def report(self):
        return Report("PC 当前连接 · 本地单调时钟", tuple(
            _metric("串口观测", name, values) for name, values in self._observations.items()))
