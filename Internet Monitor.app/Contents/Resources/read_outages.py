#!/usr/bin/env python3
"""Print a human-readable outage report from monitor logs (for Spectrum support)."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path


def parse_log(path: Path) -> list[dict]:
    events = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


def collect_events(log_dir: Path) -> list[dict]:
    """Load events from the master log and any daily rotated logs."""
    paths: list[Path] = []
    master = log_dir / "internet_monitor.log"
    if master.exists():
        paths.append(master)
    paths.extend(sorted(log_dir.glob("internet_monitor_*.log")))

    seen_keys: set[str] = set()
    events: list[dict] = []
    for path in paths:
        for ev in parse_log(path):
            key = f"{ev.get('ts')}|{ev.get('event')}|{ev.get('session_id')}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            events.append(ev)

    events.sort(key=lambda ev: ev.get("ts") or "")
    return events


def _format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return "unknown"
    total = int(float(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return ", ".join(parts)


def _friendly_time(iso_ts: str | None) -> str:
    if not iso_ts:
        return "unknown time"
    return iso_ts.replace("T", " at ").split(".")[0]


def format_report_plain(events: list[dict]) -> str:
    """Plain-English report for non-technical users."""
    lines = [
        "INTERNET OUTAGE REPORT (plain English)",
        "=" * 50,
        "",
        "This report was created automatically by Internet Outage Monitor.",
        "You can send this to Spectrum (or your internet provider) as proof.",
        "",
    ]

    outages: list[dict] = []
    current: dict | None = None

    for ev in events:
        kind = ev.get("event")
        if kind == "OUTAGE_START":
            current = {
                "start": ev.get("outage_start_ts") or ev.get("ts"),
                "failed": ev.get("failed_tests", []),
            }
        elif kind == "OUTAGE_END":
            end_ts = ev.get("outage_end_ts") or ev.get("ts")
            duration = ev.get("duration_seconds")
            if current:
                current["end"] = end_ts
                current["duration_seconds"] = duration
                outages.append(current)
                current = None
            else:
                outages.append({"start": ev.get("outage_start_ts"), "end": end_ts, "duration_seconds": duration})

    if not outages:
        lines.append("Good news: No internet outages were recorded in the log file.")
        lines.append("")
        lines.append("(If you expected outages, make sure monitoring was running at the time.)")
        return "\n".join(lines)

    lines.append(f"Total outages recorded: {len(outages)}")
    lines.append("")

    for i, o in enumerate(outages, 1):
        lines.append(f"--- Outage #{i} ---")
        lines.append(f"  When it went out:  {_friendly_time(o.get('start'))}")
        lines.append(f"  When it came back: {_friendly_time(o.get('end'))}")
        lines.append(f"  How long it lasted: {_format_duration(o.get('duration_seconds'))}")
        lines.append("")

    return "\n".join(lines)


def format_report(events: list[dict]) -> str:
    lines = [
        "INTERNET OUTAGE REPORT",
        "=" * 60,
        "",
    ]

    outages: list[dict] = []
    current: dict | None = None

    for ev in events:
        kind = ev.get("event")
        if kind == "OUTAGE_START":
            current = {
                "start": ev.get("outage_start_ts") or ev.get("ts"),
                "failed": ev.get("failed_tests", []),
                "ongoing_logs": 0,
            }
        elif kind == "OUTAGE_ONGOING" and current:
            current["ongoing_logs"] += 1
        elif kind == "OUTAGE_END":
            end_ts = ev.get("outage_end_ts") or ev.get("ts")
            duration = ev.get("duration_seconds")
            if current:
                current["end"] = end_ts
                current["duration_seconds"] = duration
                outages.append(current)
                current = None
            else:
                outages.append({"start": ev.get("outage_start_ts"), "end": end_ts, "duration_seconds": duration})

    if not outages:
        lines.append("No confirmed outages found in log.")
        return "\n".join(lines)

    for i, o in enumerate(outages, 1):
        lines.append(f"Outage #{i}")
        lines.append(f"  Started:  {o.get('start', '?')}")
        lines.append(f"  Ended:    {o.get('end', 'unknown / still open')}")
        lines.append(f"  Duration: {o.get('duration_seconds', '?')} seconds")
        if o.get("failed"):
            lines.append(f"  Failed tests at start: {', '.join(o['failed'])}")
        lines.append("")

    starts = [e for e in events if e.get("event") == "MONITOR_START"]
    if starts:
        lines.append("Monitor sessions in log:")
        for s in starts:
            lines.append(f"  - {s.get('ts')}  session={s.get('session_id')}  host={s.get('hostname')}")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize outages from monitor logs.")
    parser.add_argument(
        "--log",
        type=Path,
        default=Path.home() / "InternetTester" / "logs" / "internet_monitor.log",
        help="Path to internet_monitor.log",
    )
    args = parser.parse_args()
    if not args.log.exists():
        print(f"Log not found: {args.log}")
        return 1
    print(format_report(parse_log(args.log)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
