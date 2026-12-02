"""Sortable performance panel used by the PC serial control window."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from serial_profile import Report, load_profile


MAX_VISIBLE_ROWS = 300
MILLISECONDS = 1_000_000
COLUMNS = {
    "name": ("阶段 / 算子", 340),
    "count": ("次数", 66),
    "total_ns": ("累计 ms", 90),
    "mean_ns": ("平均 ms", 90),
    "p95_ns": ("P95 ms", 90),
    "max_ns": ("最大 ms", 90),
    "cpu_ns": ("CPU 累计 ms", 104),
}


class ProfileWindow:
    def __init__(self, root, current_profile, closed):
        self._current_profile = current_profile
        self._closed = closed
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="profile-import")
        self._loading = None
        self._live = True
        self._live_key = None
        self._report = None
        self._sort = "total_ns", True
        self._timer = None

        self.window = tk.Toplevel(root)
        self.window.title("串口调试 · 性能 Profile")
        self.window.geometry("980x560")
        self.window.minsize(790, 420)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        panel = ttk.Frame(self.window, padding=12)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(3, weight=1)

        controls = ttk.Frame(panel)
        controls.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Button(controls, text="当前连接", command=self.show_live).pack(side="left")
        self.import_button = ttk.Button(controls, text="导入 Profile…", command=self.choose_file)
        self.import_button.pack(side="left", padx=6)
        self.group = tk.StringVar(master=self.window)
        self.groups = ttk.Combobox(controls, textvariable=self.group, state="readonly", width=12)
        self.groups.pack(side="left", padx=(14, 6))
        self.groups.bind("<<ComboboxSelected>>", lambda _event: self._draw_rows())
        ttk.Label(controls, text="筛选阶段或节点").pack(side="left", padx=(10, 4))
        self.query = tk.StringVar(master=self.window)
        ttk.Entry(controls, textvariable=self.query).pack(side="left", fill="x", expand=True)
        self._query_trace = self.query.trace_add("write", lambda *_args: self._draw_rows())

        self.source = tk.StringVar(master=self.window)
        self.detail = tk.StringVar(master=self.window)
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(panel, textvariable=self.source, wraplength=940).grid(row=1, column=0, sticky="w")
        ttk.Label(panel, textvariable=self.detail, wraplength=940).grid(
            row=2, column=0, sticky="w", pady=(2, 6))
        table = ttk.Frame(panel)
        table.grid(row=3, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=tuple(COLUMNS), show="headings", selectmode="browse")
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        for column, (label, width) in COLUMNS.items():
            self.tree.heading(column, text=label, command=lambda key=column: self._choose_sort(key))
            self.tree.column(column, width=width, minwidth=60,
                             stretch=column == "name", anchor="w" if column == "name" else "e")
        ttk.Label(panel, textvariable=self.notice, wraplength=940).grid(
            row=4, column=0, sticky="w", pady=(8, 0))
        self._update()

    def choose_file(self):
        path = filedialog.askopenfilename(parent=self.window,
                                          filetypes=[("Profile 文件", ("*.log", "*.stderr", "*.jsonl", "*.json")),
                                                     ("所有文件", "*")])
        if path:
            self.import_file(Path(path))

    def import_file(self, path):
        if self._loading is not None:
            return
        self._live = False
        self.query.set("")
        self.notice.set("正在读取 Profile…")
        self.import_button.configure(state="disabled")
        self._loading = self._executor.submit(load_profile, Path(path))

    def show_live(self):
        self._live = True
        self._live_key = None
        self.query.set("")
        self.notice.set("")

    def _update(self):
        if self._loading is not None and self._loading.done():
            try:
                report = self._loading.result()
                if not self._live:
                    self._show(report, reset_group=True)
            except (OSError, ValueError) as exc:
                if not self._live:
                    self.notice.set(f"导入失败：{exc}")
            self._loading = None
            self.import_button.configure(state="normal")
        if self._live:
            profile = self._current_profile()
            key = profile, profile.revision if profile else 0
            if key != self._live_key:
                self._live_key = key
                self._show(profile.report() if profile else Report("Linux 串口调试", ()))
        self._timer = self.window.after(200, self._update)

    def _show(self, report, reset_group=False):
        self._report = report
        self.source.set(report.source)
        if self._live:
            self.detail.set("可导入板端诊断日志、基准 JSONL 或 ORT trace。" if self._live_key[0] is None
                            else "PC 计时包含串口与界面调度。可查看当前连接每项最近 128 次观测。")
        elif report.rtf is not None:
            self.detail.set(f"RTF {report.rtf:.3f} · 音频 {report.audio_ns / 1e9:.3f} s · "
                            f"服务 {report.service_ns / 1e9:.3f} s · 跳过 {report.ignored} 条")
        else:
            self.detail.set(f"各层和 ORT 分组可能重叠，累计值应在同组内比较。跳过 {report.ignored} 条。")
        groups = sorted({row.group for row in report.rows})
        self.groups.configure(values=groups)
        if reset_group or self.group.get() not in groups:
            self.group.set("ORT 算子" if "ORT 算子" in groups else groups[0] if groups else "")
        self._draw_rows()

    def _choose_sort(self, column):
        self._sort = column, not self._sort[1] if self._sort[0] == column else column != "name"
        self._draw_rows()

    def _draw_rows(self):
        if self._report is None:
            return
        needle = self.query.get().strip().casefold()
        rows = [row for row in self._report.rows if row.group == self.group.get() and
                needle in row.name.casefold()]
        column, descending = self._sort
        rows.sort(key=lambda row: getattr(row, column) if getattr(row, column) is not None else -1,
                  reverse=descending)
        self.tree.delete(*self.tree.get_children())
        for row in rows[:MAX_VISIBLE_ROWS]:
            values = [row.name, row.count]
            for key in tuple(COLUMNS)[2:]:
                duration = getattr(row, key)
                values.append("—" if duration is None else f"{duration / MILLISECONDS:.3f}")
            self.tree.insert("", "end", values=values)
        if rows:
            self.notice.set(f"显示 {min(len(rows), MAX_VISIBLE_ROWS)}/{len(rows)} 项。点击表头排序。")
        elif self._live and not self._report.rows:
            self.notice.set("实时命令计时适用于 ASR 控制模式。" if self._live_key and self._live_key[0] is None
                            else "完成一次查询或录音后即可看到 PC 计时。")
        else:
            self.notice.set("当前筛选无匹配项。")

    def close(self):
        if self._timer is not None:
            self.window.after_cancel(self._timer)
        self.query.trace_remove("write", self._query_trace)
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.window.destroy()
        self._closed()
