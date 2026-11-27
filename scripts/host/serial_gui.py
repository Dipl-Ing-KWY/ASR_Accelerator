"""Tk application for manual Linux serial debugging and PTY ASR control."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import select
import subprocess
from tempfile import NamedTemporaryFile
from threading import Event, Thread
from time import monotonic, sleep

import tkinter as tk
from tkinter import filedialog, font, ttk

from console_panel import ConsolePanel
from profile_window import ProfileWindow
from serial_app import LineFramer, READ_BYTES, open_console, summary_stub
from serial_control import ControlSession


CONTROL_MODE = "ASR 控制（PTY）"
CONSOLE_MODE = "Linux 串口调试"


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


def slow_summary_stub(text):
    sleep(1.2)
    return summary_stub(text)


class SummaryJobs:
    def __init__(self, summarize):
        self._run = summarize
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="serial-summary")
        self._waiting = deque()
        self._current = None

    def busy(self, identity):
        return ((self._current is not None and self._current[0].identity == identity) or
                any(item.identity == identity for item in self._waiting))

    def submit(self, item):
        if self.busy(item.identity):
            return False
        if len(self._waiting) >= 4:
            return False
        self._waiting.append(item)
        self._kick()
        return True

    def _kick(self):
        if self._current is None and self._waiting:
            item = self._waiting.popleft()
            self._current = item, self._executor.submit(self._run, item.text)

    def poll(self):
        if self._current is None or not self._current[1].done():
            return None
        item, future = self._current
        self._current = None
        self._kick()
        try:
            return item, future.result(), None
        except Exception as exc:
            return item, "", str(exc) or type(exc).__name__

    def close(self):
        self._waiting.clear()
        self._executor.shutdown(wait=False, cancel_futures=True)


def write_final(path, text):
    target = Path(path)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=target.parent) as output:
        output.write(text)
        output.flush()
        os.fsync(output.fileno())
        os.link(output.name, target)


class ControlWindow:
    def __init__(self, root, *, mock_binary=None, baud=115200, summarize=slow_summary_stub):
        self.root = root
        self.model = ControlSession()
        self.connection = None
        self._closing = False
        self.mock_binary = mock_binary
        self.summaries = SummaryJobs(summarize)
        self._saved = None
        self._save_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="serial-save")
        self._save_note = ""
        self._summary_item = None
        self._summary_display = ""
        self._displayed_identity = None
        self._retry = False
        self._timer = None
        self.profile_window = None
        self._active_mode = CONTROL_MODE
        self._settings = {mode: ("", str(baud)) for mode in (CONTROL_MODE, CONSOLE_MODE)}
        self.mode = tk.StringVar(master=root, value=CONTROL_MODE)
        self.mode_hint = tk.StringVar(master=root)
        self.settings_error = tk.StringVar(master=root)
        self.port = tk.StringVar(master=root)
        self.baud = tk.StringVar(master=root, value=str(baud))
        self.profile = tk.StringVar(master=root)
        self.link_text = tk.StringVar(master=root)
        self.capture_text = tk.StringVar(master=root)
        self.error_text = tk.StringVar(master=root)
        self._build(summarize)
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
                             values=(CONTROL_MODE, CONSOLE_MODE))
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
        ttk.Label(controls, text="录音配置").pack(side="left", padx=(12, 4))
        self.profiles = ttk.Combobox(controls, textvariable=self.profile, width=20, state="readonly")
        self.profiles.pack(side="left")
        self.start_button = ttk.Button(controls, text="开始", command=lambda: self.perform("start"))
        self.status_button = ttk.Button(controls, text="查询状态", command=lambda: self.perform("status"))
        self.stop_button = ttk.Button(controls, text="结束本轮", command=lambda: self.perform("stop"))
        for button in (self.start_button, self.status_button, self.stop_button):
            button.pack(side="left", padx=(6, 0))

        status = ttk.Frame(panel)
        status.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 8))
        ttk.Label(status, textvariable=self.link_text).pack(anchor="w")
        ttk.Label(status, textvariable=self.capture_text).pack(anchor="w")
        self.partial_view = self._output(panel, "实时转录", 3, 0)
        self.final_view = self._output(panel, "定稿", 3, 1)
        self.summary_view = self._output(panel, "总结", 4, 0, 2)

        actions = ttk.Frame(panel)
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.save_button = ttk.Button(actions, text="保存定稿", command=self.save)
        self.save_button.pack(side="left")
        self.retry_button = ttk.Button(actions, text="重试总结", command=self.retry)
        self.retry_button.pack(side="left", padx=6)
        ttk.Label(panel, textvariable=self.error_text, wraplength=780, justify="left").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.console = ConsolePanel(body, self._send_console, summarize)
        self._show_mode()

    def _show_mode(self):
        if self._active_mode == CONSOLE_MODE:
            self.control_panel.pack_forget()
            self.console.frame.pack(fill="both", expand=True)
            self.mode_hint.set("填写 Linux 设备路径，例如 /dev/ttyUSB0。仅在点击发送或按回车时写入。")
        else:
            self.console.frame.pack_forget()
            self.control_panel.pack(fill="both", expand=True)
            self.mode_hint.set("填写 Linux PTY（/dev/pts/N）"
                               + ("，留空启动本地 mock。" if self.mock_binary else "。"))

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
    def _output(parent, label, row, column, columnspan=1):
        group = ttk.LabelFrame(parent, text=label, padding=4)
        group.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=3, pady=3)
        text = tk.Text(group, font="TkTextFont", wrap="word", state="disabled",
                       height=4, padx=8, pady=8)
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
            else:
                self.model.disconnect()
        self._render_connection()

    def _send_console(self, data):
        if (self._active_mode != CONSOLE_MODE or self.connection is None or
                not self.connection.ready.is_set()):
            raise OSError("请先连接 Linux 串口。")
        self.connection.send(data)

    def _send(self, build):
        if self._active_mode != CONTROL_MODE:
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

    def perform(self, operation):
        self._send(lambda: self.model.command(operation, monotonic(), self.profile.get()))

    def _start_summary(self, item):
        self._summary_item = item
        self._retry = not self.summaries.submit(item)
        self._summary_display = ("总结队列已满，可重试。" if self._retry else "正在总结…")

    def retry(self):
        if self._retry and self._summary_item is not None:
            self._start_summary(self._summary_item)

    def open_profile(self):
        if self.profile_window is None:
            self.profile_window = ProfileWindow(self.root, self._current_profile, self._profile_closed)
        else:
            self.profile_window.window.lift()
        return self.profile_window

    def _current_profile(self):
        return self.model.profile if self._active_mode == CONTROL_MODE else None

    def _profile_closed(self):
        self.profile_window = None

    def save(self, filename=None):
        if self.model.final is None or self._saved is not None:
            return
        if filename is None:
            filename = filedialog.asksaveasfilename(defaultextension=".txt",
                                                    filetypes=[("UTF-8 文本", "*.txt")])
        if filename:
            self._save_note = ""
            self._saved = (self.model.final_identity,
                           self._save_executor.submit(write_final, filename, self.model.final))

    def _tick(self):
        pending = self.model.pending
        self.model.poll(monotonic())
        connection = self.connection
        if connection is not None:
            if not self._closing and not connection.overflow.is_set():
                for _ in range(32):
                    try:
                        frame = connection.incoming.get_nowait()
                    except Empty:
                        break
                    if self._active_mode == CONSOLE_MODE:
                        self.console.receive(frame)
                    else:
                        job = self.model.receive(frame)
                        self._sync_final()
                        if job:
                            self._start_summary(job)
                if pending and self.model.phase in ("UNKNOWN", "UNCONFIRMED"):
                    connection.drop_queued_command()
            if connection.stopped.is_set() and (self._closing or connection.overflow.is_set() or
                                                connection.incoming.empty()):
                error = "串口接收队列溢出，请重新连接。" if connection.overflow.is_set() else connection.error
                if error and not self._closing:
                    self.settings_error.set(error)
                    if self._active_mode == CONSOLE_MODE:
                        self.console.end()
                    else:
                        self.model.disconnect(error)
                self.connection = None
        task = self.summaries.poll()
        if task:
            item, summary, error = task
            if self.model.final_identity == item.identity:
                self._retry = error is not None
                self._summary_display = f"总结失败：{error}" if error else summary
        if self._saved is not None and self._saved[1].done():
            identity, saved = self._saved
            try:
                saved.result()
                note = "已保存 UTF-8 定稿。"
            except OSError as exc:
                note = f"保存失败：{exc}"
            if self.model.final_identity == identity:
                self._save_note = note
            self._saved = None
        self._render()
        self._render_connection()
        self._timer = self.root.after(40, self._tick)

    def _sync_final(self):
        if self._displayed_identity != self.model.final_identity:
            self._displayed_identity = self.model.final_identity
            self._summary_item = None
            self._summary_display = ""
            self._save_note = ""
            self._retry = False

    def _render(self):
        model = self.model
        self.profiles.configure(values=model.profiles)
        if self.profile.get() not in model.profiles:
            self.profile.set(model.profiles[0] if model.profiles else "")
        labels = {"DISCONNECTED": "未连接", "WAITING_HELLO": "等待应用实例",
                  "UNCONFIRMED": "等待人工核对实例", "SYNCING": "查询状态中",
                  "CONNECTED": "已同步", "UNKNOWN": "状态未知"}
        instance = f" · {model.instance}" if model.instance else ""
        self.link_text.set(labels[model.phase] + instance)
        window = (f" · {model.processed_samples}/{model.selected_window_samples} 样本"
                  f" @ {model.sample_rate_hz} Hz" if model.sample_rate_hz else "")
        pending = " · 本轮结束后停止" if model.stop_pending else ""
        suppressed = " · 预览已抑制" if model.partial_suppressed else ""
        self.capture_text.set(f"{model.state} · 会话 {model.session or '—'}{window}{pending}{suppressed}"
                              f"{' · ' + model.outcome if model.outcome else ''}")
        self.error_text.set("  ".join(filter(None, (model.error, self._save_note))))
        self._show(self.partial_view, model.partial)
        self._show(self.final_view, model.final or "")
        final_label = "定稿"
        if model.final_identity:
            instance, session = model.final_identity
            final_label += f" · {instance[-8:]} / {session}"
        self.final_view.master.configure(text=final_label)
        self._show(self.summary_view, self._summary_display)
        for button, enabled in (
            (self.confirm_button, model.phase == "UNCONFIRMED"),
            (self.start_button, model.can_command("start") and bool(model.profiles)),
            (self.stop_button, model.can_command("stop")),
            (self.status_button, model.can_command("status")),
            (self.save_button, model.final is not None and self._saved is None),
            (self.retry_button, self._retry),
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

    def close(self):
        if self._timer is not None:
            self.root.after_cancel(self._timer)
        if self.connection:
            self.connection.close()
            self.connection = None
        if self.profile_window:
            self.profile_window.close()
        self.console.close()
        self.summaries.close()
        self._save_executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def launch(mock_binary=None, baud=115200):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(f"无法打开控制窗口：{exc}") from exc
    ControlWindow(root, mock_binary=mock_binary, baud=baud)
    root.mainloop()
