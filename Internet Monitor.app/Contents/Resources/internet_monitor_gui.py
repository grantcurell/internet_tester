#!/usr/bin/env python3
"""Simple point-and-click GUI for the Internet Outage Monitor."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

# Allow imports from the same folder when launched as an app bundle.
PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from internet_monitor import DEFAULT_LOG_DIR, run_probe_cycle  # noqa: E402
from read_outages import collect_events, format_report, format_report_plain, parse_log  # noqa: E402

LOG_DIR = DEFAULT_LOG_DIR
MASTER_LOG = LOG_DIR / "internet_monitor.log"
PID_FILE = LOG_DIR / "monitor.pid"
SUPERVISOR_PID = LOG_DIR / "supervisor.pid"
START_SCRIPT = PROJECT_DIR / "start_monitor.sh"
INSTALL_SCRIPT = PROJECT_DIR / "install_launch_agent.sh"
LAUNCH_AGENT = Path.home() / "Library/LaunchAgents/com.grantcurell.internet-monitor.plist"
LABEL = "com.grantcurell.internet-monitor"

# Colors
COLOR_OK_BG = "#d4edda"
COLOR_OK_FG = "#155724"
COLOR_OUTAGE_BG = "#f8d7da"
COLOR_OUTAGE_FG = "#721c24"
COLOR_IDLE_BG = "#e9ecef"
COLOR_IDLE_FG = "#495057"
COLOR_ACCENT = "#0066cc"


def pid_alive(pid_path: Path) -> bool:
    if not pid_path.exists():
        return False
    try:
        pid = int(pid_path.read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def monitor_is_running() -> bool:
    return pid_alive(PID_FILE) or pid_alive(SUPERVISOR_PID)


def latest_log_status() -> str | None:
    """Return UP, OUTAGE, or None if unknown."""
    if not MASTER_LOG.exists():
        return None
    try:
        with open(MASTER_LOG, encoding="utf-8") as fh:
            lines = fh.readlines()[-200:]
    except OSError:
        return None
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        if '"event": "OUTAGE_START"' in line or '"event": "OUTAGE_ONGOING"' in line:
            return "OUTAGE"
        if '"event": "OUTAGE_END"' in line:
            return "UP"
        if '"event": "HEARTBEAT"' in line:
            if '"status": "OUTAGE"' in line:
                return "OUTAGE"
            if '"status": "UP"' in line:
                return "UP"
    return None


def plain_event_line(raw_line: str) -> str | None:
    import json

    try:
        ev = json.loads(raw_line)
    except json.JSONDecodeError:
        return None
    event = ev.get("event")
    ts = ev.get("ts", "")
    # Show only friendly times (strip timezone clutter for display)
    when = ts.replace("T", " at ").split(".")[0] if ts else ""

    if event == "OUTAGE_START":
        return f"⚠️  INTERNET WENT OUT — {when}"
    if event == "OUTAGE_END":
        secs = ev.get("duration_seconds")
        if secs is not None:
            mins, s = divmod(int(float(secs)), 60)
            dur = f"{mins} min {s} sec" if mins else f"{s} seconds"
            return f"✅  Internet came back — out for {dur} — {when}"
        return f"✅  Internet came back — {when}"
    if event == "MONITOR_START":
        return f"▶️  Monitoring started — {when}"
    if event == "MONITOR_STOP":
        return f"⏹️  Monitoring stopped — {when}"
    if event == "MONITOR_EXIT":
        return f"⏹️  Monitor exited — {when}"
    return None


class InternetMonitorGUI:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Internet Outage Monitor")
        self.root.minsize(640, 720)
        self.root.geometry("720x820")
        self.root.configure(bg="#f5f5f7")

        self._log_offset = 0
        self._seen_events: set[str] = set()
        self._start_in_progress = False
        self._building_ui()
        self._refresh_all()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(2000, self._poll)

    def _building_ui(self) -> None:
        pad = {"padx": 20, "pady": 8}

        header = tk.Frame(self.root, bg="#f5f5f7")
        header.pack(fill="x", **pad)
        tk.Label(
            header,
            text="Internet Outage Monitor",
            font=("Helvetica", 26, "bold"),
            bg="#f5f5f7",
            fg="#1d1d1f",
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Leave this running to catch internet dropouts and save proof for your ISP.",
            font=("Helvetica", 14),
            bg="#f5f5f7",
            fg="#636366",
            wraplength=660,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        # Status card
        self.status_frame = tk.Frame(self.root, bg=COLOR_IDLE_BG, relief="flat", bd=0)
        self.status_frame.pack(fill="x", padx=20, pady=(12, 8), ipady=24)

        self.status_icon = tk.Label(self.status_frame, text="⏸", font=("Helvetica", 48), bg=COLOR_IDLE_BG)
        self.status_icon.pack()
        self.status_label = tk.Label(
            self.status_frame,
            text="Not monitoring yet",
            font=("Helvetica", 28, "bold"),
            bg=COLOR_IDLE_BG,
            fg=COLOR_IDLE_FG,
        )
        self.status_label.pack(pady=(4, 0))
        self.status_detail = tk.Label(
            self.status_frame,
            text='Click "Start Monitoring" below to begin.',
            font=("Helvetica", 14),
            bg=COLOR_IDLE_BG,
            fg=COLOR_IDLE_FG,
            wraplength=620,
        )
        self.status_detail.pack(pady=(8, 0))

        self.outage_count_label = tk.Label(
            self.status_frame,
            text="Outages recorded (all time): —",
            font=("Helvetica", 13),
            bg=COLOR_IDLE_BG,
            fg=COLOR_IDLE_FG,
        )
        self.outage_count_label.pack(pady=(10, 0))

        # Big buttons
        btn_frame = tk.Frame(self.root, bg="#f5f5f7")
        btn_frame.pack(fill="x", **pad)

        self.start_btn = tk.Button(
            btn_frame,
            text="▶   START MONITORING",
            font=("Helvetica", 18, "bold"),
            bg="#28a745",
            fg="white",
            activebackground="#218838",
            activeforeground="white",
            relief="flat",
            padx=20,
            pady=14,
            cursor="hand2",
            command=self._start_monitoring,
        )
        self.start_btn.pack(fill="x", pady=(0, 10))

        self.stop_btn = tk.Button(
            btn_frame,
            text="⏹   STOP MONITORING",
            font=("Helvetica", 16),
            bg="#dc3545",
            fg="white",
            activebackground="#c82333",
            activeforeground="white",
            relief="flat",
            padx=20,
            pady=10,
            cursor="hand2",
            command=self._stop_monitoring,
            state="disabled",
        )
        self.stop_btn.pack(fill="x")

        # Auto-start
        auto_frame = tk.LabelFrame(
            self.root,
            text="  Optional: run in the background  ",
            font=("Helvetica", 13, "bold"),
            bg="#f5f5f7",
            fg="#1d1d1f",
            padx=12,
            pady=10,
        )
        auto_frame.pack(fill="x", padx=20, pady=12)

        self.auto_start_var = tk.BooleanVar(value=LAUNCH_AGENT.exists())
        tk.Checkbutton(
            auto_frame,
            text="Start automatically when I log in to my Mac",
            variable=self.auto_start_var,
            font=("Helvetica", 13),
            bg="#f5f5f7",
            activebackground="#f5f5f7",
            command=self._toggle_auto_start,
        ).pack(anchor="w")
        tk.Label(
            auto_frame,
            text="Turn this on once — you won't need to open this app every day.",
            font=("Helvetica", 12),
            bg="#f5f5f7",
            fg="#636366",
            wraplength=620,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        # Helper buttons
        tools = tk.Frame(self.root, bg="#f5f5f7")
        tools.pack(fill="x", padx=20, pady=4)
        tk.Button(
            tools,
            text="📁  Open Proof Logs",
            font=("Helvetica", 13),
            command=self._open_logs,
            padx=12,
            pady=8,
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            tools,
            text="📋  View Outage Report",
            font=("Helvetica", 13),
            command=self._show_report,
            padx=12,
            pady=8,
        ).pack(side="left")

        # Activity feed
        feed_frame = tk.LabelFrame(
            self.root,
            text="  What happened (newest on top)  ",
            font=("Helvetica", 13, "bold"),
            bg="#f5f5f7",
            padx=8,
            pady=8,
        )
        feed_frame.pack(fill="both", expand=True, padx=20, pady=(8, 12))

        self.feed = scrolledtext.ScrolledText(
            feed_frame,
            height=10,
            font=("Menlo", 12),
            wrap="word",
            state="disabled",
            bg="white",
            fg="#1d1d1f",
        )
        self.feed.pack(fill="both", expand=True)

        # Tips footer
        tips = tk.Label(
            self.root,
            text="Tip: Keep your Mac plugged in and awake. When the internet drops you'll hear a loud sound.",
            font=("Helvetica", 12),
            bg="#fff3cd",
            fg="#856404",
            wraplength=660,
            justify="left",
            padx=14,
            pady=10,
        )
        tips.pack(fill="x", padx=20, pady=(0, 16))

    def _set_status(self, mode: str, title: str, detail: str) -> None:
        if mode == "ok":
            bg, fg = COLOR_OK_BG, COLOR_OK_FG
            icon = "✅"
        elif mode == "outage":
            bg, fg = COLOR_OUTAGE_BG, COLOR_OUTAGE_FG
            icon = "🚨"
        elif mode == "running":
            bg, fg = COLOR_OK_BG, COLOR_OK_FG
            icon = "👀"
        else:
            bg, fg = COLOR_IDLE_BG, COLOR_IDLE_FG
            icon = "⏸"

        for widget in (self.status_frame, self.status_icon, self.status_label, self.status_detail, self.outage_count_label):
            widget.configure(bg=bg)
        self.status_icon.configure(text=icon, bg=bg)
        self.status_label.configure(text=title, fg=fg, bg=bg)
        self.status_detail.configure(text=detail, fg=fg, bg=bg)
        self.outage_count_label.configure(fg=fg, bg=bg)

    def _append_feed(self, line: str) -> None:
        self.feed.configure(state="normal")
        self.feed.insert("1.0", line + "\n")
        self.feed.configure(state="disabled")

    def _outage_count(self) -> int:
        if not LOG_DIR.exists():
            return 0
        return sum(1 for ev in collect_events(LOG_DIR) if ev.get("event") == "OUTAGE_START")

    def _refresh_status_display(self) -> None:
        running = monitor_is_running()
        log_status = latest_log_status()

        if running and log_status == "OUTAGE":
            self._set_status(
                "outage",
                "INTERNET IS OUT",
                "We're logging this right now. You'll hear a sound. Proof is being saved.",
            )
            self.start_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
        elif running:
            self._set_status(
                "running",
                "Monitoring — Internet OK",
                "Checking every few seconds. You can minimize this window.",
            )
            self.start_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
        else:
            self._set_status(
                "idle",
                "Not monitoring yet",
                'Click "Start Monitoring" below to begin.',
            )
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")

        count = self._outage_count()
        self.outage_count_label.configure(text=f"Outages recorded (all time): {count}")

    def _tail_new_events(self) -> None:
        if not MASTER_LOG.exists():
            return
        try:
            size = MASTER_LOG.stat().st_size
            if size < self._log_offset:
                self._log_offset = 0
            with open(MASTER_LOG, encoding="utf-8") as fh:
                fh.seek(self._log_offset)
                new_data = fh.read()
                self._log_offset = fh.tell()
        except OSError:
            return

        for line in new_data.splitlines():
            if line in self._seen_events:
                continue
            plain = plain_event_line(line)
            if plain:
                self._seen_events.add(line)
                self._append_feed(plain)

    def _refresh_all(self) -> None:
        self._refresh_status_display()
        self._tail_new_events()

    def _poll(self) -> None:
        self._refresh_all()
        self.root.after(2000, self._poll)

    def _run_script(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        # Do not capture output — piped stdout makes bash wait forever on our
        # background supervisor loop inside start_monitor.sh.
        return subprocess.run(
            ["/bin/bash", str(script), *args],
            cwd=str(PROJECT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

    def _start_monitoring(self) -> None:
        if not START_SCRIPT.exists():
            messagebox.showerror("Missing file", f"Cannot find:\n{START_SCRIPT}")
            return
        if self._start_in_progress:
            return
        self._start_in_progress = True
        self.start_btn.configure(state="disabled")
        self.status_detail.configure(text="Starting monitor…")
        threading.Thread(target=self._start_monitoring_worker, daemon=True).start()

    def _start_monitoring_worker(self) -> None:
        error: str | None = None
        try:
            result = self._run_script(START_SCRIPT, "start")
            if result.returncode != 0 and not monitor_is_running():
                error = "Something went wrong starting the monitor."
        except subprocess.TimeoutExpired:
            error = "Starting the monitor took too long."
        self.root.after(0, lambda: self._start_monitoring_done(error))

    def _start_monitoring_done(self, error: str | None) -> None:
        self._start_in_progress = False
        if error:
            messagebox.showerror("Could not start", error)
            self._refresh_all()
            return
        self._append_feed("▶️  You clicked Start — monitor is launching…")
        self._refresh_all()
        messagebox.showinfo(
            "You're all set!",
            "Monitoring is ON.\n\n"
            "• Leave this Mac on (plugged in is best)\n"
            "• You can minimize this window\n"
            "• If the internet drops, you'll hear a loud sound\n"
            "• Everything is saved to your Proof Logs folder",
        )

    def _stop_monitoring(self) -> None:
        if not messagebox.askyesno(
            "Stop monitoring?",
            "Are you sure you want to stop?\n\nYou won't record new outages while stopped.",
        ):
            return
        try:
            self._run_script(START_SCRIPT, "stop")
        except subprocess.TimeoutExpired:
            pass
        self._append_feed("⏹️  Monitoring stopped.")
        self._refresh_all()

    def _toggle_auto_start(self) -> None:
        want_on = self.auto_start_var.get()
        if want_on:
            if not INSTALL_SCRIPT.exists():
                messagebox.showerror("Missing file", f"Cannot find:\n{INSTALL_SCRIPT}")
                self.auto_start_var.set(False)
                return
            try:
                result = subprocess.run(
                    ["/bin/bash", str(INSTALL_SCRIPT)],
                    cwd=str(PROJECT_DIR),
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                messagebox.showerror("Timeout", "Install took too long.")
                self.auto_start_var.set(False)
                return
            if result.returncode != 0:
                messagebox.showerror("Could not enable auto-start", result.stderr or result.stdout)
                self.auto_start_var.set(False)
                return
            messagebox.showinfo(
                "Auto-start enabled",
                "This monitor will start automatically when you log in to your Mac.",
            )
        else:
            uid = os.getuid()
            subprocess.run(
                ["launchctl", "bootout", f"gui/{uid}/{LABEL}"],
                capture_output=True,
                timeout=15,
            )
            if LAUNCH_AGENT.exists():
                LAUNCH_AGENT.unlink(missing_ok=True)
            messagebox.showinfo(
                "Auto-start disabled",
                "The monitor will NOT start automatically anymore.\n"
                "Open this app and click Start when you want to monitor.",
            )

    def _open_logs(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(LOG_DIR)], check=False)

    def _show_report(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        events = collect_events(LOG_DIR)
        if not events:
            messagebox.showinfo(
                "No logs yet",
                "No outage logs yet.\n\nStart monitoring first, then check back after any internet problems.",
            )
            return

        plain = format_report_plain(events)
        technical = format_report(events)
        report_body = plain + "\n\n--- Technical details ---\n\n" + technical

        win = tk.Toplevel(self.root)
        win.title("Outage Report — for Spectrum / your ISP")
        win.geometry("680x520")
        win.minsize(520, 400)
        win.configure(bg="#f5f5f7")
        win.transient(self.root)

        tk.Label(
            win,
            text="Copy this and send it to Spectrum as proof of outages.",
            font=("Helvetica", 13),
            wraplength=620,
            justify="left",
            padx=16,
            pady=12,
            bg="#f5f5f7",
            fg="#1d1d1f",
        ).pack(anchor="w")

        text = scrolledtext.ScrolledText(
            win,
            font=("Menlo", 12),
            wrap="word",
            bg="white",
            fg="#1d1d1f",
            insertbackground="#1d1d1f",
            selectbackground="#cce4ff",
            relief="flat",
            borderwidth=1,
        )
        text.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        text.insert("1.0", report_body)
        text.configure(state="disabled")
        text.see("1.0")

        def copy_all() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(report_body)
            messagebox.showinfo("Copied", "Report copied to clipboard. Paste it into an email to Spectrum.")

        tk.Button(win, text="Copy to Clipboard", font=("Helvetica", 13), command=copy_all, padx=16, pady=8).pack(
            pady=(0, 16)
        )

        win.lift()
        win.focus_force()

    def _on_close(self) -> None:
        if monitor_is_running():
            if not messagebox.askyesno(
                "Stop monitoring and close?",
                "Closing this window will stop monitoring.\n\nClose anyway?",
            ):
                return
            try:
                self._run_script(START_SCRIPT, "stop")
            except subprocess.TimeoutExpired:
                pass
            self._append_feed("⏹️  Monitoring stopped (app closed).")
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> int:
    app = InternetMonitorGUI()
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
