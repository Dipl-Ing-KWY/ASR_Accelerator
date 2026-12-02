"""Phase B protocol state for the PC control surface."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from time import monotonic
from uuid import uuid4

from serial_profile import LinkProfile


IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")
STATES = {"READY", "STARTING", "RUNNING", "DRAINING", "FAULT"}
ERRORS = {"INVALID_REQUEST", "UNSUPPORTED_VERSION", "INSTANCE_MISMATCH", "BUSY",
          "SESSION_MISMATCH", "UNSUPPORTED_PROFILE", "SOURCE_ERROR",
          "OUTPUT_TOO_LARGE", "IO_ERROR"}
STOP_POLICY = "finish_finite_window"
REPLY_TIMEOUT = 5.0
HELLO_TIMEOUT = 7.0


@dataclass(frozen=True)
class CompletedTranscript:
    identity: tuple[str, str]
    text: str


@dataclass(frozen=True)
class Pending:
    request_id: str
    operation: str
    issued: float
    expires: float


def _is_id(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _reject_number(_value):
    raise ValueError("unexpected numeric representation")


def _check_snapshot(message, *, hello=False):
    if message.get("state") not in STATES or "session" not in message:
        raise ValueError("invalid session snapshot")
    session = message["session"]
    if session is not None and not _is_id(session):
        raise ValueError("invalid session identifier")
    if message.get("stop_policy") != STOP_POLICY:
        raise ValueError("unsupported stop policy")
    if hello:
        profiles = message.get("profiles")
        if not isinstance(profiles, list) or not all(map(_is_id, profiles)) or len(set(profiles)) != len(profiles):
            raise ValueError("invalid profile list")
        return
    for key in ("processed_samples", "selected_window_samples", "sample_rate_hz"):
        value = message.get(key)
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            raise ValueError("invalid sample counter")
    if (not message["sample_rate_hz"] or not message["selected_window_samples"] or
            message["processed_samples"] > message["selected_window_samples"]):
        raise ValueError("invalid capture window")
    if type(message.get("stop_pending")) is not bool or type(message.get("partial_suppressed")) is not bool:
        raise ValueError("invalid capture flags")
    if "outcome" not in message or message["outcome"] not in (None, "COMPLETED", "FAILED"):
        raise ValueError("invalid outcome")
    if "error" in message and message["error"] not in ERRORS:
        raise ValueError("invalid snapshot error")


def parse_board_frame(data: bytes) -> dict:
    try:
        message = json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                             parse_constant=_reject_number, parse_float=_reject_number)
        if (not isinstance(message, dict) or type(message.get("v")) is not int or
                message["v"] != 1 or not _is_id(message.get("instance"))):
            raise ValueError("invalid board frame envelope")
        kind = message.get("type")
        if kind in ("partial", "final"):
            if not _is_id(message.get("session")) or not isinstance(message.get("text"), str):
                raise ValueError("invalid transcript frame")
            message["text"].encode("utf-8")
        elif kind in ("hello", "reply", "state"):
            _check_snapshot(message, hello=kind == "hello")
            if kind == "reply":
                if not _is_id(message.get("id")) or type(message.get("ok")) is not bool:
                    raise ValueError("invalid reply")
                if (("error" in message) if message["ok"] else
                        message.get("error") not in ERRORS):
                    raise ValueError("invalid reply outcome")
        elif kind == "error":
            if message.get("error") not in ERRORS or "session" not in message:
                raise ValueError("invalid error")
            if message["session"] is not None and not _is_id(message["session"]):
                raise ValueError("invalid error session")
        else:
            raise ValueError("unknown board frame")
        return message
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("串口帧无法识别，检查应用模式后重新连接。") from exc


class ControlSession:
    """Single-owner state. Only explicit confirm/command calls return bytes."""

    def __init__(self):
        self.profile = LinkProfile()
        self.phase = "DISCONNECTED"
        self.instance = None
        self.profiles = ()
        self.state = "UNKNOWN"
        self.session = None
        self.stop_pending = False
        self.partial_suppressed = False
        self.processed_samples = 0
        self.selected_window_samples = 0
        self.sample_rate_hz = 0
        self.outcome = None
        self.partial = ""
        self.final = None
        self.final_identity = None
        self.error = ""
        self.pending: Pending | None = None
        self.last_status = None
        self._last_hello = None
        self._must_reconnect = False
        self._session_error = False

    def _forget_link(self):
        self.profile.reset_run()
        self.instance = None
        self.profiles = ()
        self.pending = None
        self.last_status = None
        self.state = "UNKNOWN"
        self.session = None
        self.partial = ""
        self.stop_pending = False
        self.partial_suppressed = False
        self.processed_samples = self.selected_window_samples = self.sample_rate_hz = 0
        self._last_hello = None
        self._session_error = False

    def connect(self):
        self._forget_link()
        self.profile = LinkProfile()
        self._must_reconnect = False
        self.phase = "WAITING_HELLO"
        self.error = ""

    def disconnect(self, reason="连接已关闭，未确认的本轮结果为 UNKNOWN。"):
        incomplete = self.session is not None or self.pending is not None
        self._forget_link()
        if incomplete:
            self.outcome = "UNKNOWN"
        self.phase = "DISCONNECTED"
        self.error = reason

    def lose_sync(self, reason, *, reconnect=False):
        self._forget_link()
        self._must_reconnect = reconnect
        self.phase = "UNKNOWN"
        self.outcome = "UNKNOWN"
        self.error = reason

    def poll(self, now):
        if self.pending and now >= self.pending.expires:
            self.lose_sync("请求超时，本轮结果为 UNKNOWN。请重新确认实例并查询状态。")
        elif self._last_hello is not None and now - self._last_hello >= HELLO_TIMEOUT:
            self.lose_sync("未收到应用心跳，结果为 UNKNOWN。请检查连接。")

    def can_command(self, op):
        if self.phase != "CONNECTED" or self.pending:
            return False
        return (op == "status" or (op == "start" and self.state == "READY") or
                (op == "stop" and self.state in ("RUNNING", "DRAINING") and
                 self.session is not None and not self.stop_pending))

    def _request(self, op, now, **fields):
        identifier = uuid4().hex
        self.pending = Pending(identifier, op, now, now + REPLY_TIMEOUT)
        message = {"v": 1, "instance": self.instance, "id": identifier, "op": op, **fields}
        return json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\n"

    def confirm(self, now):
        if self.phase != "UNCONFIRMED" or self.instance is None:
            raise ValueError("请先连接并等待应用实例。")
        self.phase = "SYNCING"
        return self._request("status", now)

    def command(self, op, now, profile=None):
        if not self.can_command(op):
            raise ValueError("当前状态不允许该操作。")
        if op == "start":
            if profile not in self.profiles:
                raise ValueError("请选择板端支持的音源。")
            return self._request(op, now, profile=profile)
        if op == "stop":
            return self._request(op, now, session=self.session)
        return self._request("status", now)

    def _hello(self, message, now):
        if self._must_reconnect or self.phase == "DISCONNECTED":
            return
        instance = message["instance"]
        if self.instance is not None and instance != self.instance:
            self.lose_sync("应用实例已改变，旧会话为 UNKNOWN。请核对新实例。")
        self.instance = instance
        self.profiles = tuple(message["profiles"])
        self._last_hello = now
        if self.phase in ("WAITING_HELLO", "UNKNOWN"):
            self.phase = "UNCONFIRMED"
        # A heartbeat can refresh the active sample count. Only correlated replies
        # and session events may change control state or complete a recording.
        progress = message.get("processed_samples")
        if (self.phase == "CONNECTED" and self.session is not None and
                message["session"] == self.session and message["state"] == self.state and
                message.get("selected_window_samples") == self.selected_window_samples and
                message.get("sample_rate_hz") == self.sample_rate_hz and
                type(progress) is int and self.processed_samples <= progress <= self.selected_window_samples):
            self.processed_samples = progress

    def _snapshot(self, message):
        self.state = message["state"]
        self.stop_pending = message["stop_pending"]
        self.partial_suppressed = message["partial_suppressed"]
        self.processed_samples = message["processed_samples"]
        self.selected_window_samples = message["selected_window_samples"]
        self.sample_rate_hz = message["sample_rate_hz"]

    def _reply(self, message, now):
        if not self.pending or message["id"] != self.pending.request_id:
            return
        operation = self.pending.operation
        issued = self.pending.issued
        self.pending = None
        self.profile.observe(f"{operation} 回复往返", issued, now)
        if not message["ok"]:
            if message["error"] in ("INSTANCE_MISMATCH", "UNSUPPORTED_VERSION"):
                self.lose_sync(message["error"], reconnect=True)
                return
            if self.phase == "SYNCING":
                self.phase = "UNCONFIRMED"
            self.error = message["error"]
            return
        state, new_session = message["state"], message["session"]
        if (operation == "start" and (state != "STARTING" or new_session is None) or
                operation == "stop" and (state not in ("RUNNING", "DRAINING") or
                                          new_session != self.session) or
                operation == "status" and (state == "READY" and new_session is not None or
                                             state in ("STARTING", "RUNNING", "DRAINING") and
                                             new_session is None)):
            self.lose_sync("控制回复状态不一致，检查连接后重新连接。", reconnect=True)
            return
        self.phase = "CONNECTED"
        self.error = ""
        self._snapshot(message)
        if operation == "status":
            self.last_status = (now, state, new_session)
        if new_session != self.session:
            self.partial = ""
            self._session_error = False
            if new_session is not None:
                self.final = self.final_identity = None
        self.session = new_session
        if operation == "start":
            self.outcome = None
            self.profile.start(issued)
        elif operation == "stop":
            self.profile.stop(issued)
        elif operation == "status" and new_session is None:
            # A status reply may report an earlier outcome. It cannot recover
            # a result frame missed while the connection was down.
            if message["outcome"] == "FAILED":
                self.outcome = "FAILED"
            elif message["outcome"] == "COMPLETED" and self.outcome != "COMPLETED":
                self.outcome = "UNKNOWN"
                self.error = "板端报告上轮完成，PC 未确认该轮定稿。"

    def receive(self, frame, now=None) -> CompletedTranscript | None:
        if self.phase == "DISCONNECTED":
            return None
        if frame.error:
            self.lose_sync("串口分帧错误。检查应用模式后重新连接。", reconnect=True)
            return None
        try:
            message = parse_board_frame(frame.data or b"")
        except ValueError as exc:
            self.lose_sync(str(exc), reconnect=True)
            return None
        kind = message["type"]
        now = monotonic() if now is None else now
        if kind == "hello":
            self._hello(message, now)
            return None
        if message["instance"] != self.instance:
            if self.instance is not None:
                self.lose_sync("收到其他实例的数据，请核对连接。")
            return None
        if kind == "reply":
            self._reply(message, now)
            return None
        if self.phase != "CONNECTED":
            return None
        if kind == "error":
            self.error = message["error"]
            if self.session and message["session"] == self.session and self.error in (
                    "SOURCE_ERROR", "OUTPUT_TOO_LARGE", "IO_ERROR"):
                self._session_error = True
            return None
        if self.session is None or message["session"] != self.session:
            return None

        identity = (self.instance, self.session)
        if kind == "partial":
            if len(frame.data) + 1 > 1024:
                self.partial_suppressed = True
            elif self.final_identity != identity and not self._session_error:
                self.partial = message["text"]
                if self.partial.strip():
                    self.profile.milestone("开始 → 首条非空预览", now)
        elif kind == "final":
            if self.final_identity == identity:
                if self.final != message["text"]:
                    self.lose_sync("同一会话收到不同的定稿，结果为 UNKNOWN。", reconnect=True)
            else:
                self.final = message["text"]
                self.final_identity = identity
                self.partial = ""
                self.profile.milestone("开始 → 定稿", now)
        elif kind == "state":
            self._snapshot(message)
            if self.state == "RUNNING":
                self.profile.milestone("开始 → 首条处理进度", now)
            if self.state not in ("READY", "FAULT"):
                return None
            self.session = None
            self.partial = ""
            self.outcome = message["outcome"]
            if self.state != "READY" or self.outcome != "COMPLETED" or self._session_error:
                self.outcome = "FAILED"
                if message.get("error"):
                    self.error = message["error"]
                return None
            if self.final_identity != identity:
                self.error = "板端已结束，PC 未收到本轮定稿。"
                self.outcome = "UNKNOWN"
            else:
                self.profile.milestone("开始 → 成功终态", now)
                if self.final and self.final.strip():
                    return CompletedTranscript(identity, self.final)
        return None
