"""Client state and validation for the explicit voice_serial_v2 UART profile."""

from __future__ import annotations

import json
import re
import time
from collections import deque
from uuid import uuid4


MAX_SPEAK_FRAME = 2048  # includes LF
MAX_TEXT_SCALARS = 200
ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
VOICE_STATES = {"BOOT", "READY", "SYNTHESIZING", "PLAYING", "DRAINING", "FAULT"}
TTS_STATES = {"QUEUED", "SYNTHESIZING", "PLAYING", "DRAINING"}
TERMINAL = {"COMPLETED", "CANCELLED", "ERROR"}
MAX_REMEMBERED_REQUEST_IDS = 256
WORK_MODES = {"asr", "tts"}
LEGACY_HELLO_MODES = WORK_MODES | {"repeat"}
VOICE_STATES_V2 = {"IDLE", "LISTENING", "RECORDING", "TRANSCRIBING",
                   "SYNTHESIZING", "PLAYING", "DRAINING", "FAULT"}
AUDIO_CHANNELS = {"input", "output"}
MAX_WAVEFORM_BINS = 24


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON contains a duplicate key")
        result[key] = value
    return result


def _valid_tts_text(text: str) -> str:
    if not isinstance(text, str) or not text:
        raise ValueError("请输入要播报的文本。")
    try:
        encoded = text.encode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise ValueError("文本包含无效 Unicode 字符。") from exc
    if len(text) > MAX_TEXT_SCALARS:
        raise ValueError("播报文本最多 200 个 Unicode 字符。")
    if any(ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F for ch in text):
        raise ValueError("播报文本不能包含换行或控制字符。")
    if not any(not ch.isspace() for ch in text):
        raise ValueError("播报文本不能全为空白。")
    if len(encoded) + 1 > MAX_SPEAK_FRAME:
        raise ValueError("播报请求超过 2 KiB 串口帧限制。")
    return text


class VoiceSession:
    """One explicit v2 client session; safe to call from UI or a future model adapter."""

    def __init__(self, *, reply_timeout=3.0, request_timeout=180.0):
        self.reply_timeout = reply_timeout
        self.request_timeout = request_timeout
        self.instance = None
        self.profile = None
        self.state = "WAITING_HELLO"
        self.capabilities = frozenset()
        self.validation_mode = None
        self.deployable = None
        self.voice_modes = frozenset()
        self.capture_controls = False
        self.capture_armed = False
        self.manual_replay = False
        self.audio_controls = False
        self.mode = None
        self.voice_state = None
        self.mic_sensitivity = None
        self.speaker_level = None
        self.waveforms = {"input": (), "output": ()}
        self.transcript = ""
        self.events = deque(maxlen=64)
        self._waveform_sequence = {"input": -1, "output": -1}
        self._pending_control = {}
        self.active = None
        self.error = ""
        self.last_event = "等待板端 voice_serial_v2 hello。"
        self._command_prefix = "g" + uuid4().hex
        self._command_counter = 0
        self._known_request_ids = set()
        self._request_id_order = deque()

    @property
    def can_submit(self):
        return (self.instance is not None and "tts_speak" in self.capabilities and
                self.state == "READY" and self.mode == "tts" and
                (not self.voice_modes or self.voice_state == "IDLE") and (self.active is None or
                self.active["phase"] in ("COMPLETED", "CANCELLED", "ERROR")))

    @property
    def can_replay(self):
        return (self.instance is not None and self.state == "READY" and
                {"manual_replay", "tts_speak"} <= self.capabilities and self.mode == "asr" and
                self.voice_state == "IDLE" and not self.capture_armed and
                bool(self.transcript.strip()) and
                (self.active is None or self.active["phase"] in
                 ("COMPLETED", "CANCELLED", "ERROR")))

    def submit_tts(self, text: str) -> bytes:
        """Validate and return one wire frame; caller must send it exactly once."""
        if self.mode != "tts":
            raise ValueError("请先切换到仅 TTS 工作模式。")
        return self._submit_speak(text)

    def submit_replay(self) -> bytes:
        """Submit the current ASR final once through the normal TTS terminal path."""
        if not self.can_replay:
            raise ValueError("复读需要板端 READY、ASR 空闲、录音停止且已有本轮转录。")
        return self._submit_speak(self.transcript)

    def _submit_speak(self, text: str) -> bytes:
        text = _valid_tts_text(text)
        if self.instance is None or "tts_speak" not in self.capabilities:
            raise ValueError("板端尚未公布 tts_speak 能力，不能发送文本。")
        if self.mode == "asr":
            if ("manual_replay" not in self.capabilities or self.voice_state != "IDLE" or
                    self.capture_armed):
                raise ValueError("当前 ASR 录音或语音处理尚未结束，不能复读。")
        elif self.mode != "tts":
            raise ValueError("当前工作模式不支持手动播报。")
        if self.state != "READY":
            raise ValueError("板端当前不处于 READY，不能播报。")
        if self.voice_modes and self.voice_state != "IDLE":
            raise ValueError("板端语音状态尚未就绪，不能播报。")
        if self.active is not None and self.active["phase"] not in ("COMPLETED", "CANCELLED", "ERROR"):
            raise ValueError("上一条播报尚未确认终态。")
        self.active = None
        self._command_counter += 1
        if len(str(self._command_counter)) > 28:
            self._command_prefix = "g" + uuid4().hex
            self._command_counter = 1
        command_id = f"{self._command_prefix}-{self._command_counter}"
        message = {"v": 2, "id": command_id, "instance": self.instance,
                   "op": "speak", "text": text}
        wire = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(wire) > MAX_SPEAK_FRAME:
            raise ValueError("播报请求超过 2 KiB 串口帧限制。")
        now = time.monotonic()
        self.active = {"command_id": command_id, "request_id": None,
                       "phase": "WAITING_REPLY", "sent_at": now,
                       "deadline": now + self.reply_timeout}
        self.error = ""
        self.last_event = "播报请求已发送，等待板端受理。"
        return wire

    def set_mode(self, mode: str) -> bytes:
        if mode not in WORK_MODES:
            raise ValueError("工作模式无效。")
        if mode not in self.voice_modes:
            raise ValueError("板端尚未声明此工作模式。")
        return self._control_frame("set_mode", {"mode": mode})

    def set_audio(self, mic_sensitivity: int, speaker_level: int) -> bytes:
        values = (mic_sensitivity, speaker_level)
        if any(type(value) is not int or not 0 <= value <= 100 for value in values):
            raise ValueError("音频参数必须是 0 到 100 的整数。")
        if not self.audio_controls:
            raise ValueError("板端尚未公布音频参数调节能力。")
        return self._control_frame("set_audio", {
            "mic_sensitivity": mic_sensitivity,
            "speaker_level": speaker_level,
        })

    def capture_control(self, operation: str) -> bytes:
        """Arm, finalize, or restart microphone capture on capable v2 boards."""
        if operation not in ("capture_start", "capture_stop", "capture_restart"):
            raise ValueError("录音操作无效。")
        if not self.capture_controls:
            raise ValueError("板端尚未公布手动录音控制能力。")
        if self.mode != "asr":
            raise ValueError("手动录音控制仅适用于 ASR 模式。")
        state = self.voice_state
        if operation == "capture_start" and state not in ("IDLE", "LISTENING"):
            raise ValueError("板端正在处理语音，当前不能开始录音。")
        if operation == "capture_stop" and (not self.capture_armed or
                                              state not in ("LISTENING", "RECORDING")):
            raise ValueError("当前没有可停止的录音。")
        if operation == "capture_restart" and state not in ("IDLE", "LISTENING", "RECORDING"):
            raise ValueError("板端正在处理语音，当前不能重新录音。")
        return self._control_frame(operation, {})

    def _control_frame(self, operation: str, values: dict) -> bytes:
        if self.instance is None or self.state == "DISCONNECTED":
            raise ValueError("请先连接并等待板端 v2 hello。")
        if self._pending_control:
            raise ValueError("上一项设置尚未收到板端确认。")
        self._command_counter += 1
        if len(str(self._command_counter)) > 28:
            self._command_prefix = "g" + uuid4().hex
            self._command_counter = 1
        command_id = f"{self._command_prefix}-{self._command_counter}"
        message = {"v": 2, "id": command_id, "instance": self.instance,
                   "op": operation, **values}
        wire = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self._pending_control[command_id] = {"op": operation, **values}
        return wire

    def clear_display(self):
        self.waveforms = {"input": (), "output": ()}
        self.transcript = ""

    def disconnect(self):
        if self.active is not None:
            self.active["phase"] = "UNKNOWN"
            self.last_event = "连接已断开；该播报结果未知，重连后不会自动重发。"
        self.instance = None
        self.capabilities = frozenset()
        self.voice_modes = frozenset()
        self.capture_controls = False
        self.capture_armed = False
        self.manual_replay = False
        self.audio_controls = False
        self._pending_control.clear()
        self.clear_display()
        self.state = "DISCONNECTED"

    def note_send_failure(self, detail: str):
        if self.active is not None:
            self.active["phase"] = "UNKNOWN"
        self.last_event = f"串口发送未确认：{detail} 播报结果未知，不会自动重发。"
        self.error = self.last_event

    def poll(self, now=None):
        now = time.monotonic() if now is None else now
        if self.active and self.active["phase"] not in ("UNKNOWN", "COMPLETED", "CANCELLED", "ERROR"):
            if now >= self.active["deadline"]:
                self.active["phase"] = "UNKNOWN"
                self.last_event = "等待板端响应超时；结果未知，禁止自动重发。"

    def receive(self, frame: bytes):
        """Consume one LF-framed UTF-8 record and return a user-facing event."""
        try:
            message = json.loads(frame.decode("utf-8", errors="strict"),
                                 object_pairs_hook=_unique_object,
                                 parse_constant=lambda _x: (_ for _ in ()).throw(ValueError("invalid JSON number")))
            if not isinstance(message, dict) or message.get("v") != 2:
                raise ValueError("not a voice_serial_v2 message")
            kind = message.get("type")
            if kind == "hello":
                return self._hello(message)
            if self.instance is None or message.get("instance") != self.instance:
                return self._reject("忽略来自旧板端实例的消息。")
            if kind == "asr_final":
                return self._asr_final(message)
            if kind == "waveform":
                return self._waveform(message)
            if kind == "voice_state":
                return self._voice_state(message)
            if kind == "reply":
                return self._reply(message)
            if kind == "tts_state":
                return self._tts_state(message)
            if kind == "tts_end":
                return self._tts_end(message)
            if kind == "error":
                return self._error(message)
            return self._reject("忽略未知 v2 消息类型。")
        except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
            return self._reject(f"忽略无效 v2 消息：{exc}")

    def _hello(self, m):
        instance, state = m.get("instance"), m.get("state")
        caps, profile = m.get("capabilities"), m.get("profile")
        if (not isinstance(instance, str) or not instance or len(instance) > 128 or
                state not in VOICE_STATES or not isinstance(caps, list) or
                any(not isinstance(x, str) for x in caps) or not isinstance(profile, str)):
            return self._reject("忽略字段不完整的 v2 hello。")
        raw_modes = m.get("voice_modes", [])
        if (not isinstance(raw_modes, list) or any(mode not in LEGACY_HELLO_MODES for mode in raw_modes)):
            return self._reject("忽略字段无效的工作模式能力。")
        capabilities = frozenset(caps)
        voice_modes = frozenset(raw_modes)
        audio_controls = m.get("audio_controls") is True
        capture_controls = "capture_controls" in capabilities
        capture_armed = m.get("capture_armed", False)
        if type(capture_armed) is not bool or (capture_armed and not capture_controls):
            return self._reject("忽略无效录音控制状态。")
        selected_mode = m.get("mode", "tts" if "tts_speak" in caps else None)
        voice_state = m.get("voice_state")
        mic_sensitivity = m.get("mic_sensitivity")
        speaker_level = m.get("speaker_level")
        if selected_mode is not None and selected_mode not in LEGACY_HELLO_MODES:
            return self._reject("忽略无效工作模式状态。")
        if voice_state is not None and voice_state not in VOICE_STATES_V2:
            return self._reject("忽略无效语音状态。")
        if (mic_sensitivity is not None and
                (type(mic_sensitivity) is not int or not 0 <= mic_sensitivity <= 100)):
            return self._reject("忽略无效麦克风灵敏度。")
        if (speaker_level is not None and
                (type(speaker_level) is not int or not 0 <= speaker_level <= 100)):
            return self._reject("忽略无效扬声器电平。")
        changed = self.instance is not None and self.instance != instance
        if changed and self.active is not None:
            self.active["phase"] = "UNKNOWN"
        if changed:
            self._known_request_ids.clear()
            self._request_id_order.clear()
        self.instance, self.state, self.profile = instance, state, profile
        self.capabilities = capabilities
        self.voice_modes = voice_modes
        self.audio_controls = audio_controls
        self.capture_controls = capture_controls
        self.manual_replay = "manual_replay" in capabilities
        self.capture_armed = capture_armed
        self.mode, self.voice_state = selected_mode, voice_state
        self.mic_sensitivity, self.speaker_level = mic_sensitivity, speaker_level
        self.validation_mode = m.get("validation_mode")
        self.deployable = m.get("deployable")
        if changed:
            self.active = None
            self._pending_control.clear()
            self._waveform_sequence = {"input": -1, "output": -1}
            self.clear_display()
        note = f"板端实例 {instance} · {profile} · {state}"
        if self.validation_mode is True:
            note += " · 验证模式"
        if "tts_speak" not in self.capabilities:
            note += " · 不支持 TTS"
        self.events.append({"type": "hello", "mode": self.mode, "voice_state": self.voice_state})
        # Periodic hello is a state snapshot; keep the terminal outcome visible.
        terminal_event_visible = (not changed and self.active is not None and
                                  self.active["phase"] in ("COMPLETED", "CANCELLED", "ERROR"))
        if not terminal_event_visible:
            self.last_event = note
        return note

    def _reply(self, m):
        pending = self._pending_control.pop(m.get("id"), None)
        if pending is not None:
            if m.get("ok") is True and m.get("accepted") is True:
                if pending["op"] == "set_mode":
                    mode = m.get("mode")
                    state = m.get("voice_state")
                    if (self.voice_modes and (mode not in self.voice_modes or
                                              state not in VOICE_STATES_V2)):
                        return self._reject("工作模式确认缺少板端状态快照。")
                    self.mode = mode if mode is not None else pending["mode"]
                    self.voice_state = state if state is not None else self.voice_state
                    self.clear_display()
                elif pending["op"].startswith("capture_"):
                    mode, state, armed = m.get("mode"), m.get("voice_state"), m.get("capture_armed")
                    if (mode not in self.voice_modes or state not in VOICE_STATES_V2 or
                            type(armed) is not bool):
                        return self._reject("录音控制确认缺少板端状态快照。")
                    self.mode, self.voice_state, self.capture_armed = mode, state, armed
                    if pending["op"] in ("capture_start", "capture_restart"):
                        self.clear_display()
                else:
                    sensitivity = m.get("mic_sensitivity")
                    speaker = m.get("speaker_level")
                    if (self.audio_controls and
                            (type(sensitivity) is not int or not 0 <= sensitivity <= 100 or
                             type(speaker) is not int or not 0 <= speaker <= 100)):
                        return self._reject("音频参数确认缺少板端状态快照。")
                    self.mic_sensitivity = sensitivity if sensitivity is not None else pending["mic_sensitivity"]
                    self.speaker_level = speaker if speaker is not None else pending["speaker_level"]
                self.events.append({"type": "control_applied", **pending})
                self.last_event = "板端设置已应用。"
            else:
                self.last_event = f"板端拒绝设置：{m.get('error', 'UNKNOWN')}。"
            return self.last_event
        active = self.active
        if (not active or active["phase"] != "WAITING_REPLY" or
                m.get("id") != active["command_id"]):
            return self._reject("忽略无匹配请求的 reply。")
        if m.get("ok") is True and m.get("accepted") is True:
            request_id = m.get("request_id")
            if not isinstance(request_id, str) or not ID_RE.fullmatch(request_id) or request_id in self._known_request_ids:
                active["phase"] = "UNKNOWN"
                return self._reject("板端受理回复中的 request_id 无效或重复；结果未知。")
            active["request_id"] = request_id
            active["phase"] = "ACCEPTED"
            active["deadline"] = time.monotonic() + self.request_timeout
            self._known_request_ids.add(request_id)
            self._request_id_order.append(request_id)
            while len(self._request_id_order) > MAX_REMEMBERED_REQUEST_IDS:
                expired = self._request_id_order.popleft()
                self._known_request_ids.discard(expired)
            self.last_event = f"板端已受理播报 {request_id}。"
            return self.last_event
        code = m.get("error", "请求被板端拒绝")
        if not isinstance(code, str):
            code = "请求被板端拒绝"
        active["phase"] = "ERROR"
        self.error = code
        self.last_event = ("本轮转录已失效，请重新录制并等待定稿。"
                           if code == "REPLAY_TEXT_MISMATCH" else f"板端拒绝播报：{code}。")
        return self.last_event

    def _tts_state(self, m):
        active = self.active
        if not active or active["phase"] != "ACCEPTED" or m.get("request_id") != active["request_id"]:
            return self._reject("忽略无匹配请求的 tts_state。")
        state = m.get("state")
        if state not in TTS_STATES:
            return self._reject("忽略无效 TTS 状态。")
        active["progress"] = state
        self.state = state if state in VOICE_STATES else self.state
        self.last_event = {"QUEUED": "播报已排队。", "SYNTHESIZING": "正在合成语音…",
                           "PLAYING": "正在播放语音…", "DRAINING": "正在等待音频排空…"}[state]
        return self.last_event

    def _tts_end(self, m):
        active = self.active
        if not active or active["phase"] != "ACCEPTED" or m.get("request_id") != active["request_id"]:
            return self._reject("忽略无匹配请求的 tts_end。")
        outcome = m.get("outcome")
        partial = m.get("partial_played")
        frames = m.get("confirmed_output_frames")
        if (outcome not in TERMINAL or type(m.get("resources_safe")) is not bool or
                partial not in (True, False, "unknown") or
                (frames is not None and (not isinstance(frames, str) or
                                         not frames.isascii() or not frames.isdecimal()))):
            return self._reject("忽略无效 TTS 终态。")
        if outcome == "COMPLETED" and partial is not False:
            return self._reject("忽略字段矛盾的 TTS 完成事件。")
        if outcome == "COMPLETED" and (m["resources_safe"] is not True or
                                         frames is None or int(frames) <= 0):
            return self._reject("忽略未确认安全排空或无有效输出帧的 TTS 完成事件。")
        active["phase"] = outcome
        active["resources_safe"] = m["resources_safe"]
        self.state = "READY" if m["resources_safe"] else "FAULT"
        active["deadline"] = float("inf")
        self.last_event = {"COMPLETED": "播报完成，板端已确认音频链路安全排空。",
                           "CANCELLED": "播报已取消。", "ERROR": "播报失败，链路状态见板端。"}[outcome]
        if not m["resources_safe"]:
            self.last_event += " 板端资源尚未确认安全。"
        return self.last_event

    def _error(self, m):
        active = self.active
        command_id, request_id = m.get("id"), m.get("request_id")
        code = str(m.get("error", "板端错误"))
        if (code == "NO_SPEECH" and command_id is None and request_id is None and
                self.capture_controls and self.mode == "asr"):
            self.last_event = "未检测到有效语音，请按「重新录制」再说一遍。"
            return self.last_event
        if active and ((command_id is not None and command_id == active["command_id"]) or
                       (request_id is not None and request_id == active["request_id"])):
            active["phase"] = "ERROR"
            self.error = code
            self.last_event = f"板端错误：{self.error}。"
            return self.last_event
        return self._reject("收到板端错误事件。")

    def _asr_final(self, message):
        text = message.get("text")
        epoch = message.get("epoch")
        if (not isinstance(text, str) or not text.strip() or len(text) > 4096 or
                (epoch is not None and not isinstance(epoch, str))):
            return self._reject("忽略无效 ASR 定稿。")
        self.transcript = text
        event = {"type": "asr_final", "text": text}
        if epoch is not None:
            event["epoch"] = epoch
        self.events.append(event)
        self.last_event = "收到语音转录定稿。"
        return self.last_event

    def _waveform(self, message):
        channel, sequence, bins = (message.get("channel"), message.get("seq"),
                                   message.get("bins"))
        if (channel not in AUDIO_CHANNELS or type(sequence) is not int or
                sequence <= self._waveform_sequence[channel] or not isinstance(bins, list) or
                not 1 <= len(bins) <= MAX_WAVEFORM_BINS):
            return self._reject("忽略无效音频波形帧。")
        normalized = []
        for pair in bins:
            if (not isinstance(pair, list) or len(pair) != 2 or
                    any(type(value) is not int or not -32768 <= value <= 32767 for value in pair) or
                    pair[0] > pair[1]):
                return self._reject("忽略越界音频波形数据。")
            normalized.append((pair[0], pair[1]))
        self._waveform_sequence[channel] = sequence
        self.waveforms[channel] = tuple(normalized)
        self.events.append({"type": "waveform", "channel": channel,
                            "seq": sequence, "bins": self.waveforms[channel]})
        return ""

    def _voice_state(self, message):
        state = message.get("state")
        if state not in VOICE_STATES_V2:
            return self._reject("忽略无效语音工作状态。")
        armed = self.capture_armed
        if "capture_armed" in message:
            armed = message["capture_armed"]
            if type(armed) is not bool or (armed and not self.capture_controls):
                return self._reject("忽略无效录音控制状态。")
        self.voice_state = state
        self.capture_armed = armed
        if message.get("mode") in LEGACY_HELLO_MODES:
            self.mode = message["mode"]
        self.events.append({"type": "voice_state", "state": state})
        self.last_event = f"板端语音状态：{state}。"
        return self.last_event

    def _reject(self, message):
        self.error = message
        self.last_event = message
        return message
