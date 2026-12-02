"""Manual serial terminal and Phase A transcript view."""

import codecs
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from serial_app import DemoRun, LineFramer, display_text, manual_command


LOG_CHARS = 200_000


class ConsolePanel:
    def __init__(self, parent, send, summarize):
        self._send = send
        self._summarize = summarize
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="console-summary")
        self._summary = None
        self.link = tk.StringVar(master=parent, value="未连接")
        self.command = tk.StringVar(master=parent)
        self.notice = tk.StringVar(master=parent)
        self.transcript = tk.StringVar(master=parent)
        self.summary = tk.StringVar(master=parent)
        self.frame = ttk.Frame(parent)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=1)

        ttk.Label(self.frame, textvariable=self.link).grid(row=0, column=0, sticky="w")
        terminal = ttk.LabelFrame(self.frame, text="串口输出", padding=4)
        terminal.grid(row=1, column=0, sticky="nsew", pady=5)
        self.log_view = tk.Text(terminal, state="disabled", height=8, wrap="char", padx=6, pady=4)
        scroll = ttk.Scrollbar(terminal, command=self.log_view.yview)
        self.log_view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_view.pack(side="left", fill="both", expand=True)

        actions = ttk.Frame(self.frame)
        actions.grid(row=2, column=0, sticky="ew")
        ttk.Label(actions, text="手动命令").pack(side="left")
        self.entry = ttk.Entry(actions, textvariable=self.command)
        self.entry.pack(side="left", fill="x", expand=True, padx=6)
        self.entry.bind("<Return>", self.send)
        self.send_button = ttk.Button(actions, text="发送", command=self.send)
        self.send_button.pack(side="left")
        self.arm_button = ttk.Button(actions, text="准备接收转录", command=self.arm)
        self.arm_button.pack(side="left", padx=(6, 0))

        settings = ttk.LabelFrame(self.frame, text="ASR 模型与量化（待板端支持）", padding=6)
        settings.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(settings, text="模型").pack(side="left")
        self.model_selector = ttk.Combobox(settings, state="disabled", width=15)
        self.model_selector.pack(side="left", padx=(6, 12))
        ttk.Label(settings, text="量化方式").pack(side="left")
        self.quantization_selector = ttk.Combobox(settings, state="disabled", width=12)
        self.quantization_selector.pack(side="left", padx=(6, 12))
        self.apply_model_settings = ttk.Button(settings, text="应用切换", state="disabled")
        self.apply_model_settings.pack(side="left")

        results = ttk.LabelFrame(self.frame, text="转录", padding=6)
        results.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        self.result_view = tk.Text(results, state="disabled", height=4, wrap="word", padx=6, pady=4)
        self.result_view.pack(fill="x")
        result_actions = ttk.Frame(results)
        result_actions.pack(anchor="w")
        self.save_button = ttk.Button(result_actions, text="保存定稿", command=self.save)
        self.save_button.pack(side="left")
        self.summary_button = ttk.Button(result_actions, text="核对后总结", command=self.request_summary)
        if summarize is not None:
            self.summary_button.pack(side="left", padx=6)
        ttk.Label(self.frame, textvariable=self.notice, wraplength=590).grid(row=5, column=0, sticky="w")
        self.reset()
        self.render(False)

    def reset(self):
        self.run = None
        self._framer = LineFramer()
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        self.log_view.configure(state="disabled")
        self.command.set("")
        self.notice.set("")
        self.transcript.set("准备接收后，手动启动板端有限录音。")
        self.summary.set("")

    def send(self, _event=None):
        try:
            self._send(manual_command(self.command.get()))
        except (OSError, ValueError) as exc:
            self.notice.set(str(exc))
        else:
            self.command.set("")
            self.notice.set("")

    def arm(self):
        self._framer.discard_pending()
        self.run = DemoRun()
        self.transcript.set(f"等待本轮转录 · {self.run.run_id}")
        self.summary.set("")
        self.notice.set("")

    def receive(self, data):
        self._append_log(self._decoder.decode(data))
        for frame in self._framer.feed(data):
            if self.run is not None:
                invalid = self.run.invalid_lines
                self.run.receive(frame)
                if self.run.invalid_lines != invalid:
                    self.notice.set("收到异常转录行，请核对串口输出。")
        if self.run is not None:
            if self.run.final:
                self.transcript.set(f"定稿 · {display_text(self.run.final.text)}")
            elif self.run.partial:
                self.transcript.set(f"实时 · {display_text(self.run.partial.text)}")
            elif self.run.interrupted:
                self.transcript.set("本轮中断，未取得定稿。")

    def _append_log(self, text):
        if not text:
            return
        text = "".join(ch if ch in "\n\t" or ch.isprintable() else f"\\u{ord(ch):04x}"
                       for ch in text if ch != "\r")
        follow = self.log_view.yview()[1] >= 0.999
        self.log_view.configure(state="normal")
        self.log_view.insert("end", text)
        excess = self.log_view.count("1.0", "end-1c", "chars")
        if excess and excess[0] > LOG_CHARS:
            self.log_view.delete("1.0", f"1.0 + {excess[0] - LOG_CHARS} chars")
        if follow:
            self.log_view.see("end")
        self.log_view.configure(state="disabled")

    def end(self):
        self.command.set("")
        self._append_log(self._decoder.decode(b"", final=True))
        self._framer.finish()
        if self.run and not self.run.final and not self.run.interrupted:
            self.transcript.set("连接已断开，未取得完整定稿。")

    def save(self, filename=None):
        if self.run is None or self.run.final is None:
            return
        if filename is None:
            filename = filedialog.asksaveasfilename(parent=self.frame, defaultextension=".txt",
                                                    filetypes=[("UTF-8 文本", "*.txt")])
        if filename:
            try:
                self.run.save_final(Path(filename))
            except OSError as exc:
                self.notice.set(f"保存失败：{exc}")
            else:
                self.notice.set("已保存 UTF-8 定稿。")

    def request_summary(self):
        if self._summarize is not None and self.run is not None and self._summary is None:
            try:
                future = self.run.request_summary(self._executor, self._summarize)
            except ValueError as exc:
                self.notice.set(str(exc))
            else:
                self._summary = self.run, future
                self.summary.set("正在总结…")

    def render(self, connected):
        if self._summary is not None and self._summary[1].done():
            run, future = self._summary
            self._summary = None
            if run is self.run:
                try:
                    self.summary.set(future.result())
                except Exception as exc:
                    self.summary.set(f"总结失败：{exc}")
        result = "\n".join(filter(None, (self.transcript.get(), self.summary.get())))
        if self.result_view.get("1.0", "end-1c") != result:
            self.result_view.configure(state="normal")
            self.result_view.delete("1.0", "end")
            self.result_view.insert("1.0", result)
            self.result_view.configure(state="disabled")
        final = self.run.final if self.run else None
        for widget, enabled in (
            (self.entry, connected), (self.send_button, connected), (self.arm_button, connected),
            (self.save_button, final is not None),
            (self.summary_button, self._summarize is not None and bool(final and final.text.strip())
             and self._summary is None),
        ):
            widget.configure(state="normal" if enabled else "disabled")

    def close(self):
        self._send = None
        self._executor.shutdown(wait=False, cancel_futures=True)
