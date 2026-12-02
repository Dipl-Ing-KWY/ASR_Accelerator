"""Tk application for manual serial debugging and ASR control."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import select
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile
from threading import Event, Thread
from time import monotonic

import tkinter as tk
from tkinter import filedialog, font, ttk

from console_panel import ConsolePanel
from profile_window import ProfileWindow
from serial_app import LineFramer, READ_BYTES, open_console
from serial_control import ControlSession
from serial_history import TranscriptHistory, history_path
from serial_voice import VoiceSession


CONTROL_MODE = "ASR 控制（PTY）"
PHYSICAL_MODE = "ASR 控制（实体串口）"
CONSOLE_MODE = "Linux 串口调试"
TTS_MODE = "语音工作台（ASR / TTS）"
VOICE_MODE_LABELS = {"asr": "ASR / 手动复读", "tts": "仅 TTS"}
VOICE_MODE_VALUES = {label: mode for mode, label in VOICE_MODE_LABELS.items()}
SOURCE_LABELS = {"navigator_mic_finite": "板载麦克风", "mock_finite_1s": "模拟音源"}


@contextmanager
def mock_endpoint(binary):
    """Own the PC end of a PTY connected to the existing mock board process."""
    import pty

    master, slave = pty.openpty()
    child = None
    try:
        os.set_blocking(master, False)
        child = subprocess.Popen([str(binary.resolve()), "--mock-pty", os.ttyname(slave)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        yield MockSerial(master, child)
    finally:
        os.close(master)
        os.close(slave)
        if child is not None:
            try:
                child.wait(timeout=2.5)
            except subprocess.TimeoutExpired:
                child.terminate()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


class MockSerial:
    def __init__(self, fd, child):
        self.fd = fd
        self.child = child

    def read(self, size):
        if self.child.poll() is not None:
            raise OSError("本地板端 mock 已退出。")
        if not select.select([self.fd], [], [], 0.1)[0]:
            return b""
        try:
            return os.read(self.fd, size)
        except BlockingIOError:
            return b""

    def write(self, data):
        remaining = memoryview(data)
        deadline = monotonic() + 1.0
        while remaining:
            if not select.select([], [self.fd], [], max(0, deadline - monotonic()))[1]:
                raise OSError("串口写入超时，未自动重发。")
            try:
                count = os.write(self.fd, remaining)
            except BlockingIOError:
                continue
            if count == 0:
                raise OSError("串口写入没有进展。")
            remaining = remaining[count:]
        return len(data)


def open_pty_console(port, baud):
    resolved = Path(port).resolve(strict=True)
    if not re.fullmatch(r"/dev/pts/[0-9]+", str(resolved)):
        raise ValueError("阶段 B 控制目前只支持 Linux PTY。实机请使用阶段 A。")
    return open_console(str(resolved), baud)


def open_physical_serial(port, baud):
    """Open the selected pySerial endpoint without sending protocol data."""
    if not port.strip():
        raise ValueError("请输入实体串口，例如 Windows COM3。")
    return open_console(port.strip(), baud)


class SerialConnection:
    """Separate receive and send workers. The UI owns the protocol state."""

    def __init__(self, open_endpoint, *, raw=False):
        self.incoming = Queue(maxsize=64)
        self.outgoing = Queue(maxsize=1)
        self.closed = Event()
        self.ready = Event()
        self.stopped = Event()
        self.overflow = Event()
        self.error = ""
        self._open = open_endpoint
        self._raw = raw
        Thread(target=self._read, name="serial-rx", daemon=True).start()

    def close(self):
        self.closed.set()

    def drop_queued_command(self):
        try:
            self.outgoing.get_nowait()
        except Empty:
            pass

    def send(self, data):
        if self.closed.is_set():
            raise OSError("串口已关闭。")
        try:
            self.outgoing.put_nowait(data)
        except Full as exc:
            raise OSError("串口发送队列已满。") from exc

    def _fail(self, exc):
        if not self.error:
            self.error = str(exc)
        self.close()

    def _write(self, port):
        try:
            while not self.closed.is_set():
                try:
                    data = self.outgoing.get(timeout=0.1)
                except Empty:
                    continue
                if self.closed.is_set():
                    return
                if port.write(data) != len(data):
                    raise OSError("串口写入不完整，未自动重发。")
        except OSError as exc:
            self._fail(exc)

    def _read(self):
        framer = None if self._raw else LineFramer()
        try:
            if self.closed.is_set():
                return
            with self._open() as port:
                if self.closed.is_set():
                    return
                writer = Thread(target=self._write, args=(port,), name="serial-tx", daemon=True)
                writer.start()
                self.ready.set()
                try:
                    while not self.closed.is_set():
                        data = port.read(READ_BYTES)
                        if not data:
                            continue
                        frames = framer.feed(data) if framer else (data,)
                        for frame in frames:
                            try:
                                self.incoming.put_nowait(frame)
                            except Full:
                                self.overflow.set()
                                self.close()
                                break
                finally:
                    self.close()
                    writer.join(timeout=1.5)
        except (OSError, RuntimeError, ValueError) as exc:
            self._fail(exc)
        finally:
            self.stopped.set()


def write_final(path, text):
    target = Path(path)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=target.parent) as output:
        output.write(text)
        output.flush()
        os.fsync(output.fileno())
        os.link(output.name, target)


class ControlWindow:
    def __init__(self, root, *, mock_binary=None, baud=115200, summarize=None,
                 initial_mode=CONTROL_MODE, initial_port="", transcript_path=None):
        self.root = root
        self.model = ControlSession()
        self.voice = VoiceSession()
        self._voice_log = deque(maxlen=300)
        self.connection = None
        self._closing = False
        self.mock_binary = mock_binary
        self._audio_dirty = False
        self._syncing_audio = False
        self._history_note = ""
        try:
            self.history = TranscriptHistory(transcript_path if transcript_path is not None else history_path())
        except (OSError, sqlite3.Error) as exc:
            self.history = TranscriptHistory(":memory:")
            self._history_note = f"会话数据库不可用，当前记录仅保留在此窗口。{exc}"
        self._history_entries = {}
        self._selected_key = None
        self._selected_text = None
        self._saved = None
        self._save_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="serial-save")
        self._save_note = ""
        self._started_at = None
        self._timer = None
        self.profile_window = None
        modes = (CONTROL_MODE, PHYSICAL_MODE, CONSOLE_MODE, TTS_MODE)
        if initial_mode not in modes:
            raise ValueError(f"unknown initial GUI mode: {initial_mode}")
        self._active_mode = initial_mode
        self._settings = {mode: ("", str(baud)) for mode in modes}
        self._settings[initial_mode] = (initial_port, str(baud))
        self.mode = tk.StringVar(master=root, value=initial_mode)
        self.mode_hint = tk.StringVar(master=root)
        self.settings_error = tk.StringVar(master=root)
        self.port = tk.StringVar(master=root)
        self.baud = tk.StringVar(master=root, value=str(baud))
        self.port.set(initial_port)
        self.profile = tk.StringVar(master=root)
        self.duration_text = tk.StringVar(master=root)
        self.link_text = tk.StringVar(master=root)
        self.capture_text = tk.StringVar(master=root)
        self.status_text = tk.StringVar(master=root)
        self.history_text = tk.StringVar(master=root)
        self.error_text = tk.StringVar(master=root)
        self._build(summarize)
        self._refresh_history()
        self._tick()

    def _build(self, summarize):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        families = {name.casefold(): name for name in font.families(self.root)}
        family = next((families[name.casefold()] for name in
                       ("Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC",
                        "WenQuanYi Micro Hei", "SimSun") if name.casefold() in families), None)
        if family:
            for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
                font.nametofont(name, root=self.root).configure(family=family)
        self.root.title("ASR 串口工作台")
        self.root.geometry("880x610")
        self.root.minsize(650, 430)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        header = ttk.Frame(self.root, padding=(14, 12, 14, 0))
        header.pack(fill="x")
        selector = ttk.Frame(header)
        selector.pack(fill="x", pady=(0, 6))
        ttk.Label(selector, text="模式").pack(side="left", padx=(0, 6))
        modes = ttk.Combobox(selector, textvariable=self.mode, state="readonly", width=20,
                             values=(CONTROL_MODE, PHYSICAL_MODE, CONSOLE_MODE, TTS_MODE))
        modes.pack(side="left")
        modes.bind("<<ComboboxSelected>>", self.change_mode)
        self.profile_button = ttk.Button(selector, text="性能 Profile", command=self.open_profile)
        self.profile_button.pack(side="right")

        settings = ttk.Frame(header)
        settings.pack(fill="x")
        ttk.Label(settings, text="串口").pack(side="left")
        ttk.Entry(settings, textvariable=self.port, width=24).pack(side="left", padx=(6, 12))
        ttk.Label(settings, text="波特率").pack(side="left")
        ttk.Entry(settings, textvariable=self.baud, width=8).pack(side="left", padx=(6, 12))
        self.connect_button = ttk.Button(settings, text="连接", command=self.connect)
        self.connect_button.pack(side="left")
        self.disconnect_button = ttk.Button(settings, text="断开", command=self.disconnect)
        self.disconnect_button.pack(side="left", padx=4)
        ttk.Label(header, textvariable=self.mode_hint).pack(anchor="w", pady=(5, 0))
        ttk.Label(header, textvariable=self.settings_error, wraplength=590).pack(anchor="w")

        body = ttk.Frame(self.root, padding=(14, 4, 14, 12))
        body.pack(fill="both", expand=True)
        panel = self.control_panel = ttk.Frame(body)
        panel.columnconfigure((0, 1), weight=1, uniform="transcripts")
        panel.rowconfigure(3, weight=3)
        panel.rowconfigure(4, weight=2)

        controls = ttk.Frame(panel)
        controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 2))
        self.confirm_button = ttk.Button(controls, text="确认实例并查询", command=self.confirm)
        self.confirm_button.pack(side="left")
        ttk.Label(controls, text="音源").pack(side="left", padx=(12, 4))
        self.profiles = ttk.Combobox(controls, textvariable=self.profile, width=15, state="readonly")
        self.profiles.pack(side="left")
        self.start_button = ttk.Button(controls, text="开始", command=lambda: self.perform("start"))
        self.status_button = ttk.Button(controls, text="刷新板端状态", command=lambda: self.perform("status"))
        self.stop_button = ttk.Button(controls, text="结束本轮", command=lambda: self.perform("stop"))
        for button in (self.start_button, self.status_button, self.stop_button):
            button.pack(side="left", padx=(6, 0))

        status = ttk.Frame(panel)
        status.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 8))
        ttk.Label(status, textvariable=self.link_text).pack(anchor="w")
        ttk.Label(status, textvariable=self.duration_text).pack(anchor="w")
        ttk.Label(status, textvariable=self.capture_text).pack(anchor="w")
        ttk.Label(status, textvariable=self.status_text).pack(anchor="w")
        self.partial_view = self._output(panel, "实时转录", 3, 0)
        self.final_view = self._output(panel, "定稿", 3, 1)
        history = ttk.LabelFrame(panel, padding=4)
        history.configure(labelwidget=ttk.Label(history, textvariable=self.history_text))
        history.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=3, pady=3)
        self.history_tree = ttk.Treeview(history, columns=("session", "instance", "time"),
                                         show="headings", selectmode="browse", height=4)
        for column, name, width in (("session", "会话", 75), ("instance", "板端实例", 250),
                                    ("time", "完成时间", 165)):
            self.history_tree.heading(column, text=name)
            self.history_tree.column(column, width=width)
        scroll = ttk.Scrollbar(history, command=self.history_tree.yview)
        self.history_tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.history_tree.pack(fill="both", expand=True)
        self.history_tree.bind("<<TreeviewSelect>>", lambda _event: self._render())

        actions = ttk.Frame(panel)
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.save_button = ttk.Button(actions, text="保存定稿", command=self.save)
        self.save_button.pack(side="left")
        ttk.Label(panel, textvariable=self.error_text, wraplength=780, justify="left").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.console = ConsolePanel(body, self._send_console, summarize)
        self.voice_panel = ttk.Frame(body)
        self.voice_panel.columnconfigure(0, weight=1)
        self.voice_panel.columnconfigure(1, weight=1)
        self.voice_panel.rowconfigure(4, weight=1)
        self.voice_panel.rowconfigure(5, weight=0)
        self.voice_panel.bind("<Configure>", self._compact_voice_layout)
        work_mode = ttk.Frame(self.voice_panel)
        work_mode.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(3, 2))
        ttk.Label(work_mode, text="工作模式").pack(side="left", padx=(0, 6))
        self.voice_mode = tk.StringVar(master=self.root, value=VOICE_MODE_LABELS["tts"])
        self.voice_mode_select = ttk.Combobox(
            work_mode, textvariable=self.voice_mode, state="disabled", width=16,
            values=tuple(VOICE_MODE_LABELS.values()))
        self.voice_mode_select.pack(side="left")
        self.voice_mode_select.bind("<<ComboboxSelected>>", self.select_voice_mode)
        self.voice_state_text = tk.StringVar(master=self.root, value="等待板端 v2 hello")
        ttk.Label(work_mode, textvariable=self.voice_state_text).pack(side="left", padx=10)

        audio_control = ttk.Frame(self.voice_panel)
        audio_control.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 3))
        ttk.Label(audio_control, text="麦克风灵敏度").grid(row=0, column=0, sticky="w")
        self.mic_sensitivity = tk.DoubleVar(master=self.root, value=50)
        self.mic_sensitivity_scale = ttk.Scale(
            audio_control, from_=0, to=100, variable=self.mic_sensitivity)
        self.mic_sensitivity_scale.grid(row=0, column=1, sticky="ew", padx=8)
        self.mic_sensitivity_text = tk.StringVar(master=self.root, value="50")
        ttk.Label(audio_control, textvariable=self.mic_sensitivity_text, width=4).grid(
            row=0, column=2, sticky="e")
        ttk.Label(audio_control, text="扬声器数字电平").grid(row=0, column=3, sticky="w", padx=(12, 0))
        self.speaker_level = tk.DoubleVar(master=self.root, value=100)
        self.speaker_level_scale = ttk.Scale(
            audio_control, from_=0, to=100, variable=self.speaker_level)
        self.speaker_level_scale.grid(row=0, column=4, sticky="ew", padx=8)
        self.speaker_level_text = tk.StringVar(master=self.root, value="100")
        ttk.Label(audio_control, textvariable=self.speaker_level_text, width=4).grid(
            row=0, column=5, sticky="e")
        self.audio_apply_button = ttk.Button(audio_control, text="应用音频参数",
                                             command=self.apply_audio_controls)
        self.audio_apply_button.grid(row=0, column=6, sticky="e", padx=(8, 0))
        audio_control.columnconfigure((1, 4), weight=1)
        for variable, label in ((self.mic_sensitivity, self.mic_sensitivity_text),
                                (self.speaker_level, self.speaker_level_text)):
            variable.trace_add("write", lambda *_args, source=variable, target=label:
                               self._audio_scale_changed(source, target))

        self.tts_group = ttk.LabelFrame(self.voice_panel, text="手动播报（最多 200 字符）", padding=4)
        self.tts_group.grid(row=2, column=0, columnspan=2, sticky="ew", padx=3, pady=(2, 4))
        self.tts_group.columnconfigure(0, weight=1)
        self.voice_input = tk.Text(self.tts_group, height=2, width=40, wrap="word", undo=True)
        self.voice_input.grid(row=0, column=0, sticky="ew")
        voice_actions = ttk.Frame(self.tts_group)
        voice_actions.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.voice_speak_button = ttk.Button(voice_actions, text="播报", command=self.speak)
        self.voice_speak_button.pack(anchor="n")
        ttk.Label(voice_actions, text="TTS 模式可直接输入文本测试").pack(anchor="n", pady=(4, 0))

        capture_actions = ttk.Frame(self.voice_panel)
        capture_actions.grid(row=3, column=0, columnspan=2, sticky="ew", padx=3, pady=(0, 2))
        self.capture_start_button = ttk.Button(
            capture_actions, text="开始录制", command=lambda: self.capture_control("capture_start"))
        self.capture_stop_button = ttk.Button(
            capture_actions, text="停止并转录", command=lambda: self.capture_control("capture_stop"))
        self.capture_restart_button = ttk.Button(
            capture_actions, text="重新录制", command=lambda: self.capture_control("capture_restart"))
        self.replay_button = ttk.Button(capture_actions, text="复读转录", command=self.replay_transcript)
        for button in (self.capture_start_button, self.capture_stop_button,
                       self.capture_restart_button, self.replay_button):
            button.pack(side="left", padx=(0, 6))
        capture_actions.grid_remove()

        self.transcript_view = self._output(self.voice_panel, "语音转录", 4, 0, height=1)
        self.waveform_frame = ttk.Frame(self.voice_panel)
        self.waveform_frame.grid(row=4, column=1, sticky="nsew", padx=3, pady=3)
        self.waveform_frame.columnconfigure(0, weight=1)
        self.waveform_frame.rowconfigure((1, 3), weight=1)
        ttk.Label(self.waveform_frame, text="输入波形 · 板载麦克风").grid(row=0, column=0, sticky="w")
        self.input_waveform = tk.Canvas(
            self.waveform_frame, height=36, background="#101c29",
            highlightthickness=1, highlightbackground="#31465a")
        self.input_waveform.grid(row=1, column=0, sticky="nsew")
        ttk.Label(self.waveform_frame, text="输出波形 · 送往扬声器的 PCM").grid(row=2, column=0, sticky="w")
        self.output_waveform = tk.Canvas(
            self.waveform_frame, height=36, background="#101c29",
            highlightthickness=1, highlightbackground="#31465a")
        self.output_waveform.grid(row=3, column=0, sticky="nsew")
        self.input_waveform.bind("<Configure>", lambda _event: self._draw_waveform("input"))
        self.output_waveform.bind("<Configure>", lambda _event: self._draw_waveform("output"))

        self.voice_log_view = self._output(self.voice_panel, "播报与板端事件", 5, 0, 2, height=2)
        self._show_mode()

    def _show_mode(self):
        if self._active_mode == CONSOLE_MODE:
            self.control_panel.pack_forget()
            self.voice_panel.pack_forget()
            self.console.frame.pack(fill="both", expand=True)
            example = "COM3" if os.name == "nt" else "/dev/ttyUSB0"
            self.mode_hint.set(f"填写串口，例如 {example}。仅在点击发送或按回车时写入。")
        else:
            self.console.frame.pack_forget()
            if self._active_mode == TTS_MODE:
                self.control_panel.pack_forget()
                self.voice_panel.pack(fill="both", expand=True)
                self.mode_hint.set("统一 voice_serial_v2 工作台。仅在板端 hello 声明对应能力后启用操作。")
            else:
                self.voice_panel.pack_forget()
                self.control_panel.pack(fill="both", expand=True)
            if self._active_mode == PHYSICAL_MODE:
                self.mode_hint.set("实体 UART 控制；连接后等待 hello，再人工确认实例并查询状态。不会自动发送或重放命令。")
            elif self._active_mode == CONTROL_MODE:
                self.mode_hint.set("填写 Linux PTY（/dev/pts/N）"
                                   + ("，留空启动本地 mock。" if self.mock_binary else "。"))

    def _compact_voice_layout(self, event=None):
        # At the minimum window size reserve room for capture controls, the final
        # transcript and both waveforms; the event pane can return when enlarged.
        if not hasattr(self, "voice_log_view"):
            return
        if self.voice_panel.winfo_height() < 330:
            self.voice_log_view.master.grid_remove()
        else:
            self.voice_log_view.master.grid()

    def change_mode(self, _event=None):
        mode = self.mode.get()
        if mode == self._active_mode or mode not in self._settings:
            return
        self.disconnect()
        self._settings[self._active_mode] = (self.port.get(), self.baud.get())
        self._active_mode = mode
        port, baud = self._settings[mode]
        self.port.set(port)
        self.baud.set(baud)
        self.settings_error.set("")
        self._show_mode()
        self._render_connection()

    @staticmethod
    def _output(parent, label, row, column, columnspan=1, height=4):
        group = ttk.LabelFrame(parent, text=label, padding=4)
        group.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=3, pady=3)
        text = tk.Text(group, font="TkTextFont", wrap="word", state="disabled",
                       height=height, padx=8, pady=4)
        scroll = ttk.Scrollbar(group, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        return text

    @staticmethod
    def _show(view, text):
        if view.get("1.0", "end-1c") == text:
            return
        view.configure(state="normal")
        view.delete("1.0", "end")
        view.insert("1.0", text)
        view.configure(state="disabled")

    def connect(self):
        if self.connection is not None:
            return
        try:
            try:
                baud = int(self.baud.get())
            except ValueError:
                raise ValueError("请输入正整数波特率。") from None
            if baud <= 0:
                raise ValueError("请输入正整数波特率。")
            path = self.port.get().strip()
            if self._active_mode == CONSOLE_MODE:
                if not path:
                    raise ValueError("请输入 Linux 串口设备路径。")
                self.console.reset()
                self.connection = SerialConnection(lambda: open_console(path, baud), raw=True)
            elif self._active_mode == PHYSICAL_MODE:
                if baud != 115200:
                    raise ValueError("ASR 控制模式的波特率固定为 115200。")
                self.model.connect()
                self.connection = SerialConnection(lambda: open_physical_serial(path, baud))
            elif self._active_mode == TTS_MODE:
                if baud != 115200:
                    raise ValueError("voice_serial_v2 波特率固定为 115200。")
                if not path:
                    raise ValueError("请输入已独占的实体串口，例如 COM3。")
                self.voice = VoiceSession()
                self._voice_log.clear()
                self._voice_log.append("连接已打开；等待明确的 v2 hello，不会自动发送。")
                self.connection = SerialConnection(lambda: open_physical_serial(path, baud))
            else:
                if baud != 115200:
                    raise ValueError("ASR 控制模式的波特率固定为 115200。")
                if not path and not self.mock_binary:
                    raise ValueError("请输入 Linux PTY，或启动时指定 --mock-binary。")
                if path:
                    endpoint = lambda: open_pty_console(path, baud)
                else:
                    mock_binary = self.mock_binary
                    endpoint = lambda: mock_endpoint(mock_binary)
                self.model.connect()
                self.connection = SerialConnection(endpoint)
            self.settings_error.set("")
            self._closing = False
        except ValueError as exc:
            self.settings_error.set(str(exc))
        self._render_connection()

    def disconnect(self):
        if self.connection is not None and not self._closing:
            self._closing = True
            self.connection.close()
            self.connection.drop_queued_command()
            if self._active_mode == CONSOLE_MODE:
                self.console.end()
            elif self._active_mode == TTS_MODE:
                self.voice.disconnect()
                self._voice_log.append(self.voice.last_event)
            else:
                self.model.disconnect()
        self._render_connection()

    def _send_console(self, data):
        if (self._active_mode != CONSOLE_MODE or self.connection is None or
                not self.connection.ready.is_set()):
            raise OSError("请先连接 Linux 串口。")
        self.connection.send(data)

    def _send(self, build):
        if self._active_mode not in (CONTROL_MODE, PHYSICAL_MODE):
            return
        try:
            if not self.connection:
                raise OSError("请先连接串口。")
            self.connection.send(build())
        except ValueError as exc:
            self.model.error = str(exc)
        except OSError as exc:
            self.model.lose_sync(str(exc))

    def confirm(self):
        self._send(lambda: self.model.confirm(monotonic()))

    def speak(self):
        if self._active_mode != TTS_MODE:
            return
        text = self.voice_input.get("1.0", "end-1c")
        try:
            self.submit_tts(text)
        except (ValueError, OSError) as exc:
            self._voice_log.append(f"未发送：{exc}")
        self._render_voice()

    def capture_control(self, operation):
        if self._active_mode != TTS_MODE:
            return
        if not self.connection or not self.connection.ready.is_set():
            self.settings_error.set("请先连接板端 v2 工作台。")
            return
        try:
            self.connection.send(self.voice.capture_control(operation))
        except (ValueError, OSError) as exc:
            self.settings_error.set(str(exc))
        else:
            self.settings_error.set("")
        self._render_voice()

    def replay_transcript(self):
        if self._active_mode != TTS_MODE:
            return
        if not self.connection or not self.connection.ready.is_set():
            self.settings_error.set("请先连接板端 v2 工作台。")
            return
        try:
            self.connection.send(self.voice.submit_replay())
        except OSError as exc:
            self.voice.note_send_failure(str(exc))
            self.settings_error.set(self.voice.last_event)
        except ValueError as exc:
            self.settings_error.set(str(exc))
        else:
            self.settings_error.set("")
        self._render_voice()

    def select_voice_mode(self, _event=None):
        mode = VOICE_MODE_VALUES.get(self.voice_mode.get())
        if not mode or not self.connection or not self.connection.ready.is_set():
            self.settings_error.set("请先连接板端 v2 工作台。")
            return
        try:
            self.connection.send(self.voice.set_mode(mode))
            self.voice.clear_display()
            self._draw_waveform("input")
            self._draw_waveform("output")
        except (ValueError, OSError) as exc:
            self.settings_error.set(str(exc))

    def apply_audio_controls(self):
        if not self.connection or not self.connection.ready.is_set():
            self.settings_error.set("请先连接板端 v2 工作台。")
            return
        sensitivity = int(round(self.mic_sensitivity.get()))
        speaker = int(round(self.speaker_level.get()))
        try:
            self.connection.send(self.voice.set_audio(sensitivity, speaker))
        except (ValueError, OSError) as exc:
            self.settings_error.set(str(exc))
        else:
            self._audio_dirty = True

    def _audio_scale_changed(self, source, label):
        label.set(str(int(round(source.get()))))
        if not self._syncing_audio:
            self._audio_dirty = True

    def _draw_waveform(self, channel):
        canvas = self.input_waveform if channel == "input" else self.output_waveform
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        middle = height / 2
        canvas.create_line(0, middle, width, middle, fill="#33485b")
        bins = self.voice.waveforms[channel]
        if not bins:
            return
        scale = 8192  # The TX profile caps the output to one quarter of full scale.
        if channel == "input":
            peak = max(abs(value) for pair in bins for value in pair)
            scale = 1 << (max(8, peak) - 1).bit_length()
        step = width / len(bins)
        color = "#57c7a4" if channel == "input" else "#81a8ff"
        for index, (low, high) in enumerate(bins):
            x = (index + 0.5) * step
            y_high = middle - (high / scale) * (height * 0.44)
            y_low = middle - (low / scale) * (height * 0.44)
            canvas.create_line(x, y_high, x, y_low, fill=color, width=max(1, step * 0.58))
        canvas.create_text(width - 5, 4, anchor="ne", text=f"±{scale} PCM", fill="#b6c4d1")

    def submit_tts(self, text):
        """Submit model- or user-provided text from the Tk owner thread exactly once."""
        if self._active_mode != TTS_MODE:
            raise ValueError("请先切换到 TTS 实体串口模式。")
        if not self.connection or not self.connection.ready.is_set():
            raise OSError("请先连接实体串口并等待串口就绪。")
        wire = self.voice.submit_tts(text)
        command_id = self.voice.active["command_id"]
        try:
            self.connection.send(wire)
        except OSError as exc:
            self.voice.note_send_failure(str(exc))
            raise
        self._voice_log.append(f"发送播报请求 {command_id}（{len(text)} 字符）；不会自动重发。")
        self._render_voice()
        return command_id

    def perform(self, operation):
        if operation == "start" and self.model.can_command("start"):
            self._started_at = monotonic()
        chosen = next((key for key in self.model.profiles
                       if SOURCE_LABELS.get(key, key) == self.profile.get()), None)
        self._send(lambda: self.model.command(operation, monotonic(), chosen))
        self._render()

    def _refresh_history(self, select=None):
        rows = self.history.entries()
        for index, (key, instance, session, stamp) in enumerate(rows):
            if key not in self._history_entries:
                self._history_entries[key] = (instance, session)
                self.history_tree.insert("", index, iid=str(key),
                                         values=(session, instance, stamp.replace("T", " ", 1)))
        self.history_text.set(f"已完成会话 · {len(rows)}")
        if rows:
            key = str(select if select is not None else rows[0][0])
            self.history_tree.selection_set(key)
            self.history_tree.see(key)

    def open_profile(self):
        if self.profile_window is None:
            self.profile_window = ProfileWindow(self.root, self._current_profile, self._profile_closed)
        else:
            self.profile_window.window.lift()
        return self.profile_window

    def _current_profile(self):
        return self.model.profile if self._active_mode in (CONTROL_MODE, PHYSICAL_MODE) else None

    def _profile_closed(self):
        self.profile_window = None

    def save(self, filename=None):
        if self._selected_text is None or self._saved is not None:
            return
        if filename is None:
            filename = filedialog.asksaveasfilename(defaultextension=".txt",
                                                    filetypes=[("UTF-8 文本", "*.txt")])
        if filename:
            self._save_note = ""
            self._saved = self._save_executor.submit(write_final, filename, self._selected_text)

    def _tick(self):
        pending = self.model.pending
        self.model.poll(monotonic())
        connection = self.connection
        if self._active_mode == TTS_MODE:
            self.voice.poll()
        if connection is not None:
            if not self._closing and not connection.overflow.is_set():
                for _ in range(32):
                    try:
                        frame = connection.incoming.get_nowait()
                    except Empty:
                        break
                    if self._active_mode == CONSOLE_MODE:
                        self.console.receive(frame)
                    elif self._active_mode == TTS_MODE:
                        event = (f"串口帧错误：{frame.error}" if frame.error else
                                 self.voice.receive(frame.data or b""))
                        voice_events = list(self.voice.events)
                        self.voice.events.clear()
                        event_types = {voice_event["type"] for voice_event in voice_events}
                        if event and not event_types.intersection(
                                {"hello", "asr_final", "waveform", "voice_state"}):
                            self._voice_log.append(event)
                        for voice_event in voice_events:
                            if voice_event["type"] == "asr_final":
                                continue
                            elif voice_event["type"] == "hello" and self.voice.mode:
                                if self.voice.mode in VOICE_MODE_LABELS:
                                    self.voice_mode.set(VOICE_MODE_LABELS[self.voice.mode])
                            elif voice_event["type"] == "voice_state":
                                continue
                            elif voice_event["type"] == "control_applied":
                                if voice_event["op"] == "set_mode":
                                    self.voice_mode.set(VOICE_MODE_LABELS[voice_event["mode"]])
                                else:
                                    self._audio_dirty = False
                    else:
                        completed = self.model.receive(frame)
                        if completed:
                            try:
                                self._refresh_history(self.history.add(completed))
                                self._save_note = ""
                            except sqlite3.Error as exc:
                                self._history_note = f"本轮定稿写入会话历史失败：{exc}"
                                self.history_tree.selection_remove(self.history_tree.selection())
                if pending and self.model.phase in ("UNKNOWN", "UNCONFIRMED"):
                    connection.drop_queued_command()
            if connection.stopped.is_set() and (self._closing or connection.overflow.is_set() or
                                                connection.incoming.empty()):
                error = "串口接收队列溢出，请重新连接。" if connection.overflow.is_set() else connection.error
                if error and not self._closing:
                    self.settings_error.set(error)
                    if self._active_mode == CONSOLE_MODE:
                        self.console.end()
                    elif self._active_mode == TTS_MODE:
                        self.voice.disconnect()
                        if error:
                            self._voice_log.append(f"串口错误：{error}")
                        self._voice_log.append(self.voice.last_event)
                    else:
                        self.model.disconnect(error)
                self.connection = None
        if self._saved is not None and self._saved.done():
            try:
                self._saved.result()
                note = "已保存 UTF-8 定稿。"
            except OSError as exc:
                note = f"保存失败：{exc}"
            self._save_note = note
            self._saved = None
        self._render()
        self._render_voice()
        self._render_connection()
        self._timer = self.root.after(40, self._tick)

    def _render(self):
        model = self.model
        sources = tuple(SOURCE_LABELS.get(key, key) for key in model.profiles)
        self.profiles.configure(values=sources, state="readonly" if model.can_command("start") else "disabled")
        if self.profile.get() not in sources:
            self.profile.set(sources[0] if sources else "")
        labels = {"DISCONNECTED": "未连接", "WAITING_HELLO": "等待应用实例",
                  "UNCONFIRMED": "等待人工核对实例", "SYNCING": "查询状态中",
                  "CONNECTED": "已同步", "UNKNOWN": "状态未知"}
        instance = f" · {model.instance}" if model.instance else ""
        self.link_text.set(labels[model.phase] + instance)
        if model.sample_rate_hz:
            seconds = model.selected_window_samples / model.sample_rate_hz
            limits = f"录音时长：板端固定 {seconds:.1f} 秒"
        else:
            limits = "录音时长：连接并确认后显示"
        if self._active_mode == PHYSICAL_MODE:
            limits += " · 连续录音与外部音频口待板端支持"
        self.duration_text.set(limits)
        window = (f" · 已转录输入 {model.processed_samples / model.sample_rate_hz:.1f}/{seconds:.1f} 秒"
                  if model.sample_rate_hz and model.session else "")
        pending = " · 本轮结束后停止" if model.stop_pending else ""
        suppressed = " · 预览已抑制" if model.partial_suppressed else ""
        states = {"READY": "待录音", "STARTING": "正在准备模型和音频采集，请等候",
                  "RUNNING": "录音转录中", "DRAINING": "正在生成定稿并释放采集",
                  "FAULT": "板端故障", "UNKNOWN": "等待确认板端状态"}
        capture = states[model.state]
        if model.pending and model.pending.operation == "start":
            capture = "正在发送开始请求，等待板端确认…"
        elif model.state == "STARTING" and self._started_at is not None:
            capture += f"（已等候 {monotonic() - self._started_at:.0f} 秒）"
        outcomes = {"COMPLETED": "本轮已完成", "FAILED": "本轮失败", "UNKNOWN": "定稿未确认"}
        outcome = f" · {outcomes[model.outcome]}" if model.outcome else ""
        self.capture_text.set(f"{capture} · 会话 {model.session or '—'}{window}{pending}{suppressed}{outcome}")
        if model.pending and model.pending.operation == "status":
            self.status_text.set("正在向板端查询…")
        elif model.last_status:
            at, state, session = model.last_status
            age = max(0, int(monotonic() - at))
            self.status_text.set(f"上次查询（{age} 秒前）：{states[state]} · 会话 {session or '—'}")
        else:
            self.status_text.set("")
        self.error_text.set("  ".join(filter(None, (model.error, self._save_note, self._history_note))))
        self._show(self.partial_view, model.partial)
        selection = self.history_tree.selection()
        key = int(selection[0]) if selection else None
        if key != self._selected_key:
            self._selected_key = key
            self._selected_text = self.history.get(key) if key else None
        final_label = "会话定稿"
        if key is not None:
            instance, session = self._history_entries[key]
            final_label += f" · {instance[-8:]} / {session}"
        elif model.final_identity and model.outcome == "COMPLETED":
            self._selected_text = model.final
        else:
            self._selected_text = None
        self._show(self.final_view, self._selected_text or "")
        self.final_view.master.configure(text=final_label)
        for button, enabled in (
            (self.confirm_button, model.phase == "UNCONFIRMED"),
            (self.start_button, model.can_command("start") and bool(model.profiles)),
            (self.stop_button, model.can_command("stop")),
            (self.status_button, model.can_command("status")),
            (self.save_button, self._selected_text is not None and self._saved is None),
        ):
            button.configure(state="normal" if enabled else "disabled")

    def _render_connection(self):
        connection = self.connection
        active = connection is not None and not connection.closed.is_set()
        self.connect_button.configure(state="normal" if connection is None else "disabled")
        self.disconnect_button.configure(state="normal" if active else "disabled")
        if self._active_mode == CONSOLE_MODE:
            connected = active and connection.ready.is_set()
            if connection is None:
                self.console.link.set("未连接")
            elif not active:
                self.console.link.set("正在断开…")
            else:
                self.console.link.set("已连接" if connected else "正在打开串口…")
            self.console.render(connected)

    def _render_voice(self):
        if self._active_mode != TTS_MODE:
            return
        connection = self.connection
        connected = connection is not None and connection.ready.is_set() and not connection.closed.is_set()
        if not connected:
            state = "未连接" if connection is None else "正在打开/断开串口…"
        else:
            mode = VOICE_MODE_LABELS.get(self.voice.mode, "等待工作模式")
            voice_state = self.voice.voice_state or self.voice.state
            if self.voice.state == "BOOT":
                voice_state = "板端模型预热中"
            state = f"{mode} · {voice_state} · {self.voice.last_event}"
            if self.voice.instance:
                state = f"{self.voice.instance} · {state}"
        self.voice_state_text.set(state)
        available_modes = tuple(VOICE_MODE_LABELS[mode] for mode in ("asr", "tts")
                                if mode in self.voice.voice_modes)
        self.voice_mode_select.configure(values=available_modes)
        mode_capable = connected and bool(available_modes)
        self.voice_mode_select.configure(state="readonly" if mode_capable else "disabled")
        self.audio_apply_button.configure(
            state="normal" if connected and self.voice.audio_controls and
            not self.voice._pending_control else "disabled")
        self.mic_sensitivity_scale.configure(
            state="normal" if connected and self.voice.audio_controls and
            not self.voice.manual_replay else "disabled")
        self.speaker_level_scale.configure(
            state="normal" if connected and self.voice.audio_controls else "disabled")
        if not self._audio_dirty:
            self._syncing_audio = True
            try:
                if self.voice.mic_sensitivity is not None:
                    self.mic_sensitivity.set(self.voice.mic_sensitivity)
                if self.voice.speaker_level is not None:
                    self.speaker_level.set(self.voice.speaker_level)
            finally:
                self._syncing_audio = False
        speak_enabled = (connected and self.voice.can_submit and self.voice.mode == "tts")
        self.voice_speak_button.configure(state="normal" if speak_enabled else "disabled")
        # Keep the text entry available for local testing as soon as the user selects
        # the TTS work mode, even before the board sends its first hello.
        tts_mode = self.voice_mode.get() == VOICE_MODE_LABELS["tts"]
        if tts_mode:
            self.tts_group.grid()
            self.capture_start_button.master.grid_remove()
        else:
            self.tts_group.grid_remove()
            self.capture_start_button.master.grid()
        capture_enabled = (connected and self.voice.state == "READY" and
                           self.voice.capture_controls and not self.voice._pending_control)
        state = self.voice.voice_state
        not_busy = state not in ("TRANSCRIBING", "SYNTHESIZING", "PLAYING", "DRAINING", "FAULT")
        self.capture_start_button.configure(
            state="normal" if capture_enabled and state in ("IDLE", "LISTENING") else "disabled")
        self.capture_stop_button.configure(
            state="normal" if capture_enabled and self.voice.capture_armed and
            state in ("LISTENING", "RECORDING") else "disabled")
        self.capture_restart_button.configure(
            state="normal" if capture_enabled and not_busy and
            state in ("IDLE", "LISTENING", "RECORDING") else "disabled")
        self.replay_button.configure(
            state="normal" if connected and not self.voice._pending_control and
            self.voice.can_replay else "disabled")
        self._show(self.voice_log_view, "\n".join(self._voice_log))
        self._show(self.transcript_view, self.voice.transcript)
        self._draw_waveform("input")
        self._draw_waveform("output")

    def close(self):
        if self._timer is not None:
            self.root.after_cancel(self._timer)
        if self.connection:
            self.connection.close()
            self.connection = None
        if self.profile_window:
            self.profile_window.close()
        self.console.close()
        self.history.close()
        self._save_executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def launch(mock_binary=None, baud=115200, *, initial_mode=CONTROL_MODE, initial_port="",
           auto_connect=False):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(f"无法打开控制窗口：{exc}") from exc
    window = ControlWindow(root, mock_binary=mock_binary, baud=baud, initial_mode=initial_mode,
                           initial_port=initial_port)
    if auto_connect:
        root.after_idle(window.connect)
    root.mainloop()
