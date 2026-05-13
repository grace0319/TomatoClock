import tkinter as tk
from tkinter import messagebox
import time
import threading
import winsound
import json
import os

# ── 配置默认值 ──────────────────────────────────────────────
DEFAULT_CONFIG = {
    "work_minutes": 25,
    "short_break_minutes": 5,
    "long_break_minutes": 15,
    "long_break_interval": 4,   # 几个番茄后进行长休息
    "auto_start_break": False,
    "auto_start_work": False,
}

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

# ── 颜色主题 ────────────────────────────────────────────────
THEMES = {
    "work":        {"bg": "#c0392b", "btn": "#e74c3c", "text": "#ffffff", "label": "专注时间"},
    "short_break": {"bg": "#27ae60", "btn": "#2ecc71", "text": "#ffffff", "label": "短休息"},
    "long_break":  {"bg": "#2980b9", "btn": "#3498db", "text": "#ffffff", "label": "长休息"},
}

TOMATO = "🍅"


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                return {**DEFAULT_CONFIG, **cfg}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ── 提示音 ───────────────────────────────────────────────────
def beep_done():
    """非阻塞播放提示音"""
    def _play():
        for _ in range(3):
            winsound.Beep(880, 200)
            time.sleep(0.1)
    threading.Thread(target=_play, daemon=True).start()


# ── 主应用 ───────────────────────────────────────────────────
class PomodoroApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()

        # 状态
        self.mode = "work"          # work / short_break / long_break
        self.running = False
        self.paused = False
        self.remaining = 0          # 剩余秒数
        self.completed_pomodoros = 0
        self._timer_thread = None
        self._stop_event = threading.Event()

        self._build_ui()
        self._apply_theme()
        self._reset_timer()

    # ── UI 构建 ─────────────────────────────────────────────
    def _build_ui(self):
        self.root.title("番茄钟")
        self.root.resizable(False, False)
        self.root.geometry("360x520")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # 顶部模式选择
        top = tk.Frame(self.root, pady=10)
        top.pack(fill=tk.X)
        self.mode_btns = {}
        modes = [("work", "专注"), ("short_break", "短休息"), ("long_break", "长休息")]
        for key, label in modes:
            b = tk.Button(
                top, text=label, font=("微软雅黑", 10),
                relief=tk.FLAT, cursor="hand2", padx=12, pady=4,
                command=lambda k=key: self._switch_mode(k)
            )
            b.pack(side=tk.LEFT, padx=6)
            self.mode_btns[key] = b

        # 模式标签
        self.lbl_mode = tk.Label(self.root, font=("微软雅黑", 14, "bold"))
        self.lbl_mode.pack(pady=(4, 0))

        # 大圆形计时显示区
        self.canvas = tk.Canvas(self.root, width=260, height=260, highlightthickness=0)
        self.canvas.pack(pady=10)
        self.arc_bg = self.canvas.create_oval(10, 10, 250, 250, width=8, outline="#ffffff")
        self.arc_prog = self.canvas.create_arc(
            10, 10, 250, 250, start=90, extent=0,
            style=tk.ARC, width=8, outline="#ffffff"
        )
        self.lbl_time = self.canvas.create_text(
            130, 120, text="25:00",
            font=("微软雅黑", 52, "bold"), fill="#ffffff"
        )
        self.lbl_sub = self.canvas.create_text(
            130, 180, text="",
            font=("微软雅黑", 11), fill="#dddddd"
        )

        # 番茄计数
        self.lbl_tomatoes = tk.Label(self.root, font=("微软雅黑", 16))
        self.lbl_tomatoes.pack()

        # 控制按钮
        btn_frame = tk.Frame(self.root, pady=10)
        btn_frame.pack()

        self.btn_start = tk.Button(
            btn_frame, text="开始", font=("微软雅黑", 13, "bold"),
            width=8, height=1, relief=tk.FLAT, cursor="hand2",
            command=self._toggle_start
        )
        self.btn_start.pack(side=tk.LEFT, padx=8)

        self.btn_reset = tk.Button(
            btn_frame, text="重置", font=("微软雅黑", 13),
            width=6, height=1, relief=tk.FLAT, cursor="hand2",
            command=self._reset_timer
        )
        self.btn_reset.pack(side=tk.LEFT, padx=8)

        # 设置按钮
        self.btn_settings = tk.Button(
            self.root, text="⚙  设置", font=("微软雅黑", 10),
            relief=tk.FLAT, cursor="hand2",
            command=self._open_settings
        )
        self.btn_settings.pack(pady=(4, 0))

    # ── 主题 ────────────────────────────────────────────────
    def _apply_theme(self):
        t = THEMES[self.mode]
        self.root.configure(bg=t["bg"])
        for w in (self.lbl_mode, self.lbl_tomatoes, self.btn_settings):
            w.configure(bg=t["bg"], fg=t["text"])
        self.canvas.configure(bg=t["bg"])
        for w in self.mode_btns.values():
            w.configure(bg=t["bg"], fg="#cccccc", activebackground=t["btn"])
        self.mode_btns[self.mode].configure(
            fg="#ffffff", relief=tk.GROOVE, bg=t["btn"]
        )
        self.btn_start.configure(bg=t["btn"], fg=t["text"], activebackground=t["bg"])
        self.btn_reset.configure(bg=t["btn"], fg=t["text"], activebackground=t["bg"])
        for frm in self.root.winfo_children():
            if isinstance(frm, tk.Frame):
                frm.configure(bg=t["bg"])
        self.lbl_mode.configure(text=t["label"])

    # ── 计时逻辑 ────────────────────────────────────────────
    def _get_total_seconds(self):
        m = {
            "work": self.cfg["work_minutes"],
            "short_break": self.cfg["short_break_minutes"],
            "long_break": self.cfg["long_break_minutes"],
        }
        return m[self.mode] * 60

    def _reset_timer(self):
        self._stop_timer()
        self.remaining = self._get_total_seconds()
        self.running = False
        self.paused = False
        self.btn_start.configure(text="开始")
        self._update_display(self.remaining, self._get_total_seconds())

    def _toggle_start(self):
        if not self.running:
            self.running = True
            self.paused = False
            self.btn_start.configure(text="暂停")
            self._start_timer()
        else:
            if not self.paused:
                self.paused = True
                self.running = False
                self._stop_timer()
                self.btn_start.configure(text="继续")
            else:
                self.paused = False
                self.running = True
                self.btn_start.configure(text="暂停")
                self._start_timer()

    def _start_timer(self):
        self._stop_event.clear()
        self._timer_thread = threading.Thread(target=self._run, daemon=True)
        self._timer_thread.start()

    def _stop_timer(self):
        self._stop_event.set()

    def _run(self):
        total = self._get_total_seconds()
        while self.remaining > 0 and not self._stop_event.is_set():
            self.root.after(0, self._update_display, self.remaining, total)
            time.sleep(1)
            if not self._stop_event.is_set():
                self.remaining -= 1
        if not self._stop_event.is_set():
            self.root.after(0, self._on_timer_done)

    def _on_timer_done(self):
        self.running = False
        self.btn_start.configure(text="开始")
        beep_done()

        if self.mode == "work":
            self.completed_pomodoros += 1
            self._update_tomatoes()
            interval = self.cfg["long_break_interval"]
            next_mode = "long_break" if self.completed_pomodoros % interval == 0 else "short_break"
            msg = f"第 {self.completed_pomodoros} 个番茄完成！\n{'去享受长休息吧 🎉' if next_mode == 'long_break' else '去短暂休息一下吧 ☕'}"
            messagebox.showinfo("时间到！", msg, parent=self.root)
            if self.cfg["auto_start_break"]:
                self._switch_mode(next_mode)
                self._toggle_start()
            else:
                self._switch_mode(next_mode)
        else:
            messagebox.showinfo("休息结束", "休息时间结束，准备好继续专注了吗？💪", parent=self.root)
            if self.cfg["auto_start_work"]:
                self._switch_mode("work")
                self._toggle_start()
            else:
                self._switch_mode("work")

    # ── 显示更新 ────────────────────────────────────────────
    def _update_display(self, remaining, total):
        mins, secs = divmod(remaining, 60)
        self.canvas.itemconfig(self.lbl_time, text=f"{mins:02d}:{secs:02d}")
        # 进度弧
        ratio = 1 - remaining / total if total > 0 else 0
        extent = -360 * ratio
        self.canvas.itemconfig(self.arc_prog, extent=extent)
        # 副标题
        sub = f"第 {self.completed_pomodoros + (1 if self.mode == 'work' else 0)} 个番茄" if self.mode == "work" else ""
        self.canvas.itemconfig(self.lbl_sub, text=sub)

    def _update_tomatoes(self):
        n = self.completed_pomodoros
        display = TOMATO * min(n, self.cfg["long_break_interval"])
        self.lbl_tomatoes.configure(text=display)

    # ── 切换模式 ────────────────────────────────────────────
    def _switch_mode(self, mode):
        self._stop_timer()
        self.mode = mode
        self.running = False
        self.paused = False
        self._apply_theme()
        self._reset_timer()

    # ── 设置窗口 ────────────────────────────────────────────
    def _open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.resizable(False, False)
        win.geometry("300x340")
        win.grab_set()
        win.configure(bg="#f4f4f4")

        fields = [
            ("专注时长（分钟）", "work_minutes"),
            ("短休息时长（分钟）", "short_break_minutes"),
            ("长休息时长（分钟）", "long_break_minutes"),
            ("长休息间隔（番茄数）", "long_break_interval"),
        ]
        entries = {}
        for i, (label, key) in enumerate(fields):
            tk.Label(win, text=label, bg="#f4f4f4", font=("微软雅黑", 10)).grid(
                row=i, column=0, padx=16, pady=8, sticky=tk.W)
            var = tk.StringVar(value=str(self.cfg[key]))
            e = tk.Entry(win, textvariable=var, width=6, font=("微软雅黑", 10))
            e.grid(row=i, column=1, padx=8)
            entries[key] = var

        auto_break = tk.BooleanVar(value=self.cfg["auto_start_break"])
        auto_work  = tk.BooleanVar(value=self.cfg["auto_start_work"])
        tk.Checkbutton(win, text="休息结束自动开始工作", variable=auto_work,
                       bg="#f4f4f4", font=("微软雅黑", 10)).grid(
            row=4, column=0, columnspan=2, padx=16, pady=4, sticky=tk.W)
        tk.Checkbutton(win, text="工作结束自动开始休息", variable=auto_break,
                       bg="#f4f4f4", font=("微软雅黑", 10)).grid(
            row=5, column=0, columnspan=2, padx=16, pady=4, sticky=tk.W)

        def save():
            try:
                for key, var in entries.items():
                    val = int(var.get())
                    assert val > 0
                    self.cfg[key] = val
                self.cfg["auto_start_break"] = auto_break.get()
                self.cfg["auto_start_work"]  = auto_work.get()
                save_config(self.cfg)
                self._reset_timer()
                win.destroy()
            except Exception:
                messagebox.showerror("错误", "请输入有效的正整数", parent=win)

        tk.Button(win, text="保存", command=save,
                  font=("微软雅黑", 11, "bold"),
                  bg="#c0392b", fg="white", relief=tk.FLAT,
                  padx=20, pady=4, cursor="hand2").grid(
            row=6, column=0, columnspan=2, pady=16)

    def _on_close(self):
        self._stop_timer()
        self.root.destroy()


# ── 入口 ────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    app = PomodoroApp(root)
    root.mainloop()
