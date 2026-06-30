#!/usr/bin/env python3
"""
Internet connectivity monitor for macOS.

Continuously probes external connectivity, logs every outage with precise
timestamps, and alerts loudly when the internet drops.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Reuse one worker pool for the life of the monitor — creating a new pool every
# cycle was leaking threads/stacks on macOS over long runs.
_PROBE_POOL = ThreadPoolExecutor(max_workers=9, thread_name_prefix="probe")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_LOG_DIR = Path.home() / "InternetTester" / "logs"
DEFAULT_INTERVAL = 3.0  # seconds between probe cycles
DEFAULT_PROBE_TIMEOUT = 2.0  # per-probe timeout (parallel — whole cycle ~= this)
DEFAULT_FAILURE_THRESHOLD = 1  # one dead cycle = outage (cycles complete in ~2s)
DEFAULT_RECOVERY_THRESHOLD = 1  # consecutive successful cycles before OUTAGE_END
OUTAGE_ONGOING_LOG_INTERVAL = 30.0  # seconds between OUTAGE_ONGOING audit entries

# Multiple independent targets — outage requires ALL probes to fail.
PING_HOSTS = ("1.1.1.1", "8.8.8.8", "208.67.222.222")  # Cloudflare, Google, OpenDNS
DNS_HOSTS = ("google.com", "cloudflare.com", "apple.com")
HTTP_URLS = (
    "http://connectivitycheck.gstatic.com/generate_204",
    "http://captive.apple.com/hotspot-detect.html",
    "https://1.1.1.1/cdn-cgi/trace",
)

ALERT_SOUND = "/System/Library/Sounds/Sosumi.aiff"
FALLBACK_SOUND = "/System/Library/Sounds/Basso.aiff"


@dataclass
class ProbeResult:
    name: str
    ok: bool
    detail: str
    latency_ms: float | None = None


@dataclass
class CycleResult:
    timestamp: datetime
    probes: list[ProbeResult] = field(default_factory=list)

    def _probes_by_kind(self, prefix: str) -> list[ProbeResult]:
        return [p for p in self.probes if p.name.startswith(prefix)]

    @property
    def internet_up(self) -> bool:
        """Up unless external ping AND HTTP both fail (avoids DNS-only false positives)."""
        pings = self._probes_by_kind("ping:")
        https = self._probes_by_kind("http:")
        if not pings or not https:
            return all(p.ok for p in self.probes)
        return any(p.ok for p in pings) or any(p.ok for p in https)

    @property
    def internet_down(self) -> bool:
        return not self.internet_up

    def failed_probe_names(self) -> list[str]:
        return [p.name for p in self.probes if not p.ok]

    def summary(self) -> dict[str, Any]:
        return {
            "internet_up": self.internet_up,
            "failed": self.failed_probe_names(),
            "probes": [
                {
                    "name": p.name,
                    "ok": p.ok,
                    "detail": p.detail,
                    "latency_ms": p.latency_ms,
                }
                for p in self.probes
            ],
        }


# ---------------------------------------------------------------------------
# Logging (append-only, fsync, crash-safe)
# ---------------------------------------------------------------------------

class EventLogger:
    """Write structured, append-only log lines with immediate disk sync."""

    def __init__(self, log_dir: Path):
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        self.master_log = self.log_dir / "internet_monitor.log"
        self.daily_log = self.log_dir / f"internet_monitor_{datetime.now().strftime('%Y-%m-%d')}.log"
        self.meta_file = self.log_dir / "monitor_meta.json"

    def _now_iso(self) -> str:
        return datetime.now().astimezone().isoformat(timespec="milliseconds")

    def _write_line(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, sort_keys=True) + "\n"
        encoded = line.encode("utf-8")
        for path in (self.master_log, self.daily_log):
            with open(path, "ab") as fh:
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())

    def log(self, event: str, **fields: Any) -> None:
        record = {
            "ts": self._now_iso(),
            "event": event,
            "session_id": self.session_id,
            "pid": os.getpid(),
            **fields,
        }
        self._write_line(record)
        # Avoid mirroring every OUTAGE_ONGOING line to stderr — during long outages
        # that duplicates huge JSON blobs through the shell redirect and balloons RAM.
        if event != "OUTAGE_ONGOING":
            human = f"[{record['ts']}] {event}"
            if fields:
                extras = ", ".join(f"{k}={v}" for k, v in fields.items() if k != "probes")
                if extras:
                    human += f" | {extras}"
            print(human, file=sys.stderr, flush=True)

    def write_meta(self, data: dict[str, Any]) -> None:
        payload = json.dumps(data, indent=2) + "\n"
        tmp = self.meta_file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(self.meta_file)


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------

def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )


def probe_ping(host: str, timeout: float) -> ProbeResult:
    name = f"ping:{host}"
    start = time.perf_counter()
    wait_ms = int(max(500, timeout * 1000))
    try:
        # -c 1 single packet; macOS -W is wait time in milliseconds
        result = _run(
            ["ping", "-c", "1", "-W", str(wait_ms), host],
            timeout + 0.5,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        if result.returncode == 0:
            return ProbeResult(name, True, "reply received", round(elapsed_ms, 2))
        return ProbeResult(name, False, "no reply", round(elapsed_ms, 2))
    except subprocess.TimeoutExpired:
        return ProbeResult(name, False, "timeout", round((time.perf_counter() - start) * 1000, 2))
    except Exception as exc:  # noqa: BLE001 — log probe failures, never crash monitor
        return ProbeResult(name, False, f"error: {exc}")


def probe_dns(host: str, timeout: float) -> ProbeResult:
    name = f"dns:{host}"
    start = time.perf_counter()
    old_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        addrs = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        elapsed_ms = (time.perf_counter() - start) * 1000
        ips = sorted({item[4][0] for item in addrs})[:3]
        return ProbeResult(name, True, f"resolved to {', '.join(ips)}", round(elapsed_ms, 2))
    except socket.gaierror as exc:
        return ProbeResult(name, False, f"resolution failed: {exc}", round((time.perf_counter() - start) * 1000, 2))
    except Exception as exc:  # noqa: BLE001
        return ProbeResult(name, False, f"error: {exc}", round((time.perf_counter() - start) * 1000, 2))
    finally:
        socket.setdefaulttimeout(old_timeout)


def probe_http(url: str, timeout: float) -> ProbeResult:
    name = f"http:{url}"
    start = time.perf_counter()
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "InternetMonitor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            elapsed_ms = (time.perf_counter() - start) * 1000
            code = resp.getcode()
            ok = 200 <= code < 400 or code == 204
            return ProbeResult(name, ok, f"HTTP {code}", round(elapsed_ms, 2))
    except urllib.error.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        # Some captive-portal checks return unexpected codes; still means TCP worked
        ok = exc.code in (200, 204, 301, 302)
        return ProbeResult(name, ok, f"HTTP {exc.code}", round(elapsed_ms, 2))
    except Exception as exc:  # noqa: BLE001
        return ProbeResult(name, False, str(exc)[:200], round((time.perf_counter() - start) * 1000, 2))


def run_probe_cycle(timeout: float) -> CycleResult:
    """Run all probes in parallel so a dead network completes in ~timeout seconds."""
    ts = datetime.now().astimezone()
    jobs: list[tuple[str, Any, Any]] = []

    pool = _PROBE_POOL
    for host in PING_HOSTS:
        jobs.append(("ping", host, pool.submit(probe_ping, host, timeout)))
    for host in DNS_HOSTS:
        jobs.append(("dns", host, pool.submit(probe_dns, host, timeout)))
    for url in HTTP_URLS:
        jobs.append(("http", url, pool.submit(probe_http, url, timeout)))

    probes: list[ProbeResult] = []
    for kind, target, future in jobs:
        try:
            probes.append(future.result(timeout=timeout + 1))
        except Exception as exc:  # noqa: BLE001
            label = f"{kind}:{target}"
            probes.append(ProbeResult(label, False, f"error: {exc}"))

    return CycleResult(timestamp=ts, probes=probes)


# ---------------------------------------------------------------------------
# macOS alerts
# ---------------------------------------------------------------------------

def play_alert_sound(repeat: int = 3) -> None:
    sound = ALERT_SOUND if Path(ALERT_SOUND).exists() else FALLBACK_SOUND
    for _ in range(repeat):
        try:
            subprocess.run(["afplay", sound], check=False, timeout=10)
        except Exception:  # noqa: BLE001
            subprocess.run(["say", "Internet outage detected"], check=False, timeout=15)
            break
        time.sleep(0.15)


def show_outage_notification(message: str) -> None:
    safe = message.replace('"', '\\"').replace("\n", " ")
    script = (
        f'display notification "{safe}" '
        f'with title "INTERNET OUTAGE" subtitle "Connectivity lost" sound name "Sosumi"'
    )
    subprocess.run(["osascript", "-e", script], check=False, timeout=5)


def flash_terminal_red() -> None:
    """Flash terminal background red — obvious when running in Terminal/iTerm."""
    if not sys.stderr.isatty():
        return
    # Red background, white bold text
    sys.stderr.write("\033[41m\033[1m\033[97m *** INTERNET OUTAGE DETECTED *** \033[0m\n")
    sys.stderr.flush()


def show_outage_dialog(message: str) -> None:
    """Non-blocking dialog via osascript in background."""
    safe = message.replace('"', '\\"')
    script = (
        f'display dialog "{safe}" with title "INTERNET OUTAGE DETECTED" '
        f'buttons {{"OK"}} default button "OK" with icon caution giving up after 30'
    )
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Monitor loop
# ---------------------------------------------------------------------------

class InternetMonitor:
    def __init__(
        self,
        log_dir: Path,
        interval: float,
        probe_timeout: float,
        failure_threshold: int,
        recovery_threshold: int,
        heartbeat_every: int,
        alert_dialog: bool,
    ):
        self.logger = EventLogger(log_dir)
        self.interval = interval
        self.probe_timeout = probe_timeout
        self.failure_threshold = failure_threshold
        self.recovery_threshold = recovery_threshold
        self.heartbeat_every = heartbeat_every
        self.alert_dialog = alert_dialog

        self.consecutive_failures = 0
        self.consecutive_successes = 0
        self.in_outage = False
        self.outage_start: datetime | None = None
        self.outage_start_cycle: CycleResult | None = None
        self.cycle_count = 0
        self.running = True
        self._last_ongoing_log_at: float | None = None

    def handle_signal(self, signum: int, _frame: Any) -> None:
        self.logger.log("MONITOR_STOP", signal=signum, reason="signal received")
        self.running = False

    def _alert_outage(self, cycle: CycleResult) -> None:
        flash_terminal_red()
        failed = ", ".join(cycle.failed_probe_names())
        msg = f"All connectivity probes failed at {cycle.timestamp.isoformat()}. Failed: {failed}"
        show_outage_notification(msg)
        if self.alert_dialog:
            show_outage_dialog(msg)
        play_alert_sound(repeat=3)

    def _maybe_start_outage(self, cycle: CycleResult) -> None:
        if self.in_outage:
            return
        if self.consecutive_failures < self.failure_threshold:
            return
        self.in_outage = True
        self.outage_start = cycle.timestamp
        self.outage_start_cycle = cycle
        self._last_ongoing_log_at = time.time()
        self.logger.log(
            "OUTAGE_START",
            outage_start_ts=cycle.timestamp.isoformat(timespec="milliseconds"),
            consecutive_failures=self.consecutive_failures,
            failed_tests=cycle.failed_probe_names(),
            probes=cycle.summary()["probes"],
        )
        self._alert_outage(cycle)

    def _maybe_end_outage(self, cycle: CycleResult) -> None:
        if not self.in_outage:
            return
        if self.consecutive_successes < self.recovery_threshold:
            return
        duration_s = None
        if self.outage_start:
            duration_s = round((cycle.timestamp - self.outage_start).total_seconds(), 3)
        self.logger.log(
            "OUTAGE_END",
            outage_start_ts=self.outage_start.isoformat(timespec="milliseconds") if self.outage_start else None,
            outage_end_ts=cycle.timestamp.isoformat(timespec="milliseconds"),
            duration_seconds=duration_s,
            probes=cycle.summary()["probes"],
        )
        self.in_outage = False
        self.outage_start = None
        self.outage_start_cycle = None
        self._last_ongoing_log_at = None
        show_outage_notification(f"Internet restored after {duration_s}s outage")
        play_alert_sound(repeat=1)

    def run(self) -> int:
        signal.signal(signal.SIGINT, self.handle_signal)
        signal.signal(signal.SIGTERM, self.handle_signal)

        self.logger.log(
            "MONITOR_START",
            hostname=platform.node(),
            platform=platform.platform(),
            python=sys.version.split()[0],
            interval_seconds=self.interval,
            probe_timeout_seconds=self.probe_timeout,
            failure_threshold=self.failure_threshold,
            recovery_threshold=self.recovery_threshold,
            ping_hosts=list(PING_HOSTS),
            dns_hosts=list(DNS_HOSTS),
            http_urls=list(HTTP_URLS),
            log_dir=str(self.logger.log_dir),
            master_log=str(self.logger.master_log),
        )
        self.logger.write_meta(
            {
                "session_id": self.logger.session_id,
                "pid": os.getpid(),
                "started_at": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                "log_dir": str(self.logger.log_dir),
                "master_log": str(self.logger.master_log),
            }
        )

        while self.running:
            cycle_start = time.perf_counter()
            self.cycle_count += 1
            cycle = run_probe_cycle(self.probe_timeout)

            if cycle.internet_up:
                self.consecutive_failures = 0
                self.consecutive_successes += 1
                self._maybe_end_outage(cycle)
            else:
                self.consecutive_successes = 0
                self.consecutive_failures += 1
                if self.in_outage:
                    now = time.time()
                    if (
                        self._last_ongoing_log_at is None
                        or now - self._last_ongoing_log_at >= OUTAGE_ONGOING_LOG_INTERVAL
                    ):
                        self._last_ongoing_log_at = now
                        self.logger.log(
                            "OUTAGE_ONGOING",
                            failed_tests=cycle.failed_probe_names(),
                            consecutive_failures=self.consecutive_failures,
                        )
                else:
                    self.logger.log(
                        "PROBE_FAILURE",
                        internet_down=True,
                        consecutive_failures=self.consecutive_failures,
                        failed_tests=cycle.failed_probe_names(),
                        probes=cycle.summary()["probes"],
                    )
                self._maybe_start_outage(cycle)

            if self.cycle_count % self.heartbeat_every == 0:
                self.logger.log(
                    "HEARTBEAT",
                    cycle=self.cycle_count,
                    status="OUTAGE" if self.in_outage else "UP",
                    consecutive_failures=self.consecutive_failures,
                )

            elapsed = time.perf_counter() - cycle_start
            sleep_for = max(0.0, self.interval - elapsed)
            # Interruptible sleep
            end_sleep = time.time() + sleep_for
            while self.running and time.time() < end_sleep:
                time.sleep(min(0.25, end_sleep - time.time()))

        if self.in_outage and self.outage_start:
            self.logger.log(
                "OUTAGE_END",
                reason="monitor stopped during active outage",
                outage_start_ts=self.outage_start.isoformat(timespec="milliseconds"),
                outage_end_ts=datetime.now().astimezone().isoformat(timespec="milliseconds"),
            )

        self.logger.log("MONITOR_EXIT", cycles_completed=self.cycle_count)
        return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Monitor internet connectivity and log outages with precise timestamps.",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=DEFAULT_LOG_DIR,
        help=f"Directory for log files (default: {DEFAULT_LOG_DIR})",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help=f"Seconds between probe cycles (default: {DEFAULT_INTERVAL})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_PROBE_TIMEOUT,
        help=f"Per-probe timeout in seconds (default: {DEFAULT_PROBE_TIMEOUT})",
    )
    parser.add_argument(
        "--failure-threshold",
        type=int,
        default=DEFAULT_FAILURE_THRESHOLD,
        help=f"Consecutive failed cycles before declaring outage (default: {DEFAULT_FAILURE_THRESHOLD})",
    )
    parser.add_argument(
        "--recovery-threshold",
        type=int,
        default=DEFAULT_RECOVERY_THRESHOLD,
        help=f"Consecutive successful cycles before clearing outage (default: {DEFAULT_RECOVERY_THRESHOLD})",
    )
    parser.add_argument(
        "--heartbeat-every",
        type=int,
        default=60,
        help="Log a HEARTBEAT event every N cycles (default: 60)",
    )
    parser.add_argument(
        "--no-dialog",
        action="store_true",
        help="Skip the modal dialog on outage (notifications and sound still run)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if platform.system() != "Darwin":
        print("Warning: this script is designed for macOS.", file=sys.stderr)

    args = parse_args(argv or sys.argv[1:])
    monitor = InternetMonitor(
        log_dir=args.log_dir,
        interval=args.interval,
        probe_timeout=args.timeout,
        failure_threshold=args.failure_threshold,
        recovery_threshold=args.recovery_threshold,
        heartbeat_every=args.heartbeat_every,
        alert_dialog=not args.no_dialog,
    )
    return monitor.run()


if __name__ == "__main__":
    raise SystemExit(main())
