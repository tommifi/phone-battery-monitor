"""Daily Telegram heartbeat for the Pi and the ZUK phone (read-only).

Builds one compact status message from the Pi itself and from the last rows of
zuk_vitals.csv. The first line is [OK] or [ALERT]; warnings follow with "!".
Only [ALERT] messages are sent (all of them with --always). Silence means
no alert, or a dead Pi unless the weekly alive day is enabled.
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

VITALS_PATH = Path.home() / "zuk_vitals.csv"
THERMAL_PATH = Path("/sys/class/thermal/thermal_zone0/temp")
TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"
TG_TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
TG_CHAT_ENV = "TELEGRAM_CHAT_ID"
CMD_TIMEOUT_SECONDS = 15
SEND_TIMEOUT_SECONDS = 15
SYSTEM_SERVICES = ("tailscaled", "x1205-ups")
USER_SERVICES = ("battery-monitor", "zuk-vitals.timer")
ROWS_24H = 48
GUARD_PATH = Path.home() / "zuk_reboot_guard.csv"
GUARD_TRIGGERS = ("would_reboot", "reboot")
ALIVE_WEEKDAY: int | None = None  # 0 = Monday; None = alerts only
STALE_SECONDS = 3600
LOW_LEVEL_PCT = 30.0
HEALTHD_HIGH_PCT = 40.0
ADB_FAIL_WARN = 6
DISK_WARN_PCT = 90.0
TEMP_WARN_MC = 80000.0
UPS_MIN_VOLTS = 3.8
RESUME_LEVEL_PCT = 40.0
STOP_LEVEL_PCT = 80.0
PORT_MARGIN_PCT = 5.0

logger = logging.getLogger("zuk_heartbeat")


def run_cmd(args: list[str]) -> str:
    """Run a read-only command and return its stripped stdout.

    Args:
        args: Command and arguments.

    Returns:
        Stdout text, or an empty string on timeout or OS error.
    """
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=CMD_TIMEOUT_SECONDS,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as err:
        logger.error("command failed (%s): %s", args[0], type(err).__name__)
        return ""
    return result.stdout.strip()


def to_float(value: str) -> float | None:
    """Convert a string to float.

    Args:
        value: Text to convert.

    Returns:
        The float value, or None if the text is empty or not numeric.
    """
    try:
        return float(value)
    except ValueError:
        return None


def read_first_token(path: Path) -> str:
    """Return the first whitespace-delimited token of a text file.

    Args:
        path: File to read.

    Returns:
        The token, or an empty string if the file is unreadable or empty.
    """
    try:
        parts = path.read_text(encoding="utf-8").split()
    except OSError:
        return ""
    return parts[0] if parts else ""


def service_states() -> list[str]:
    """Collect systemctl is-active states for the watched units.

    Returns:
        List of "name=state" strings.
    """
    states = []
    for name in SYSTEM_SERVICES:
        state = run_cmd(["systemctl", "is-active", name]) or "unknown"
        states.append(f"{name}={state}")
    for name in USER_SERVICES:
        state = run_cmd(["systemctl", "--user", "is-active", name]) or "unknown"
        states.append(f"{name}={state}")
    return states


def last_ups_line() -> str:
    """Return the text after ' UPS ' in the latest x1205-ups journal line.

    Returns:
        Up to 80 characters of that line, or "none" if absent.
    """
    out = run_cmd(["journalctl", "-u", "x1205-ups", "-S", "-1 hour", "--no-pager"])
    matches = [line for line in out.splitlines() if " UPS " in line]
    if not matches:
        return "none"
    return matches[-1].split(" UPS ", 1)[1][:80]


def ups_warnings(line: str) -> list[str]:
    """Derive warnings from the UPS status text.

    Args:
        line: Text after ' UPS ' in the x1205-ups journal, or "none".

    Returns:
        Warning strings (empty if the UPS looks fine).
    """
    if line == "none":
        return ["no UPS log line in the last hour"]
    warns: list[str] = []
    match = re.match(r"\s*([\d.]+)V", line)
    volts = to_float(match.group(1)) if match else None
    if volts is not None and volts < UPS_MIN_VOLTS:
        warns.append(f"UPS cell low: {volts:.2f} V")
    if "ac=ok" not in line:
        warns.append("UPS does not report mains ok")
    return warns


def port_warnings(level: float | None, usb_powered: str) -> list[str]:
    """Flag a USB port state that contradicts the 40-80% charge window.

    Args:
        level: Battery level in percent, or None if unknown.
        usb_powered: "true" or "false" as read from dumpsys battery.

    Returns:
        Warning strings (empty if the port state is consistent).
    """
    if level is None:
        return []
    if usb_powered == "false" and level < RESUME_LEVEL_PCT - PORT_MARGIN_PCT:
        return [f"port off, level {level:.0f}% below resume"]
    if usb_powered == "true" and level > STOP_LEVEL_PCT + PORT_MARGIN_PCT:
        return [f"port on, level {level:.0f}% above stop"]
    return []


def pi_section() -> tuple[list[str], list[str]]:
    """Build the Pi part of the message.

    Returns:
        Tuple of (info lines, warning strings).
    """
    lines: list[str] = []
    warns: list[str] = []
    up_s = to_float(read_first_token(Path("/proc/uptime")))
    if up_s is None:
        warns.append("cannot read Pi uptime")
    else:
        lines.append(f"Pi: up {up_s / 86400:.1f} d")
    temp = to_float(read_first_token(THERMAL_PATH))
    if temp is not None:
        lines.append(f"Pi: cpu {temp / 1000:.1f} C")
        if temp > TEMP_WARN_MC:
            warns.append(f"Pi cpu hot: {temp / 1000:.1f} C")
    try:
        usage = shutil.disk_usage("/")
        used_pct = usage.used / usage.total * 100
        lines.append(f"Pi: disk / {used_pct:.0f}% used")
        if used_pct > DISK_WARN_PCT:
            warns.append(f"Pi disk almost full: {used_pct:.0f}%")
    except OSError:
        warns.append("cannot read Pi disk usage")
    throttled = run_cmd(["vcgencmd", "get_throttled"]) or "n/a"
    lines.append(f"Pi: {throttled}")
    states = service_states()
    lines.append("Services: " + " ".join(states))
    warns.extend(f"service {s}" for s in states if not s.endswith("=active"))
    ups = last_ups_line()
    lines.append("UPS: " + ups)
    warns.extend(ups_warnings(ups))
    return lines, warns


def read_tail_rows(path: Path, count: int) -> list[dict[str, str]]:
    """Read the last rows of a CSV file.

    Args:
        path: CSV path.
        count: Number of rows to keep.

    Returns:
        The last rows as dicts, or an empty list if unreadable.
    """
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return []
    return rows[-count:]


def row_age_minutes(row: dict[str, str], now: datetime) -> float | None:
    """Return the age of a vitals row in minutes.

    Args:
        row: CSV row with a timestamp_utc field.
        now: Current time (timezone-aware).

    Returns:
        Age in minutes, or None if the timestamp is missing or invalid.
    """
    try:
        stamp = datetime.fromisoformat(row["timestamp_utc"])
    except (KeyError, ValueError):
        return None
    return (now - stamp).total_seconds() / 60


def zuk_section(
    rows: list[dict[str, str]], now: datetime
) -> tuple[list[str], list[str]]:
    """Build the ZUK part of the message from the last 24 h of vitals.

    Args:
        rows: Recent rows of zuk_vitals.csv.
        now: Current time (timezone-aware).

    Returns:
        Tuple of (info lines, warning strings).
    """
    if not rows:
        return ["ZUK: no vitals data"], ["no vitals data in CSV"]
    last = rows[-1]
    warns: list[str] = []
    age_min = row_age_minutes(last, now)
    if age_min is None or age_min * 60 > STALE_SECONDS:
        warns.append("vitals logger stale or unreadable")
    fails = sum(1 for r in rows if r.get("adb_ok") != "1")
    if last.get("adb_ok") != "1":
        warns.append("ZUK unreachable over ADB Wi-Fi in the last sample")
    elif fails >= ADB_FAIL_WARN:
        warns.append(f"{fails} failed ADB reads in the last 24 h")
    level = to_float(last.get("level_pct", ""))
    if level is not None and level < LOW_LEVEL_PCT:
        warns.append(f"ZUK level low: {level:.0f}%")
    healthd = to_float(last.get("healthd_pct", ""))
    if healthd is not None and healthd > HEALTHD_HIGH_PCT:
        warns.append(f"ZUK healthd high: {healthd:.0f}%")
    levels = [v for r in rows if (v := to_float(r.get("level_pct", ""))) is not None]
    min_level = f"{min(levels):.0f}" if levels else "n/a"
    warns.extend(port_warnings(level, last.get("usb_powered", "")))
    up = to_float(last.get("phone_uptime_s", ""))
    uptime_h = f"{up / 3600:.0f} h" if up is not None else "n/a"
    age_text = f"{age_min:.0f} min ago" if age_min is not None else "unknown"
    lines = [
        (
            f"ZUK: level {last.get('level_pct') or 'n/a'}% "
            f"usb_powered={last.get('usb_powered') or 'n/a'} "
            f"status={last.get('status') or 'n/a'} "
            f"{last.get('wakefulness') or 'n/a'}"
        ),
        f"ZUK: healthd {last.get('healthd_pct') or '<0.1'}% up {uptime_h}",
        f"ZUK 24h: min level {min_level}%, adb failures {fails}/{len(rows)}",
        f"Vitals last row: {age_text}",
    ]
    return lines, warns


def guard_section(now: datetime) -> tuple[list[str], list[str]]:
    """Summarise the latest decisions of the reboot guard.

    Args:
        now: Current time (timezone-aware).

    Returns:
        Tuple of (info lines, warning strings).
    """
    rows = read_tail_rows(GUARD_PATH, ROWS_24H)
    if not rows:
        return ["Guard: no decisions"], ["reboot guard has no decisions"]
    last = rows[-1]
    warns: list[str] = []
    age = row_age_minutes(last, now)
    if age is None or age * 60 > STALE_SECONDS:
        warns.append("reboot guard stale or unreadable")
    triggers = sum(1 for r in rows if r.get("decision") in GUARD_TRIGGERS)
    line = (
        f"Guard: last {last.get('decision')}/{last.get('reason')}, "
        f"{triggers} trigger(s) in 24h"
    )
    return [line], warns


def build_message(now: datetime) -> str:
    """Build the full heartbeat message.

    Args:
        now: Current time (timezone-aware).

    Returns:
        The message text, starting with [OK] or [ALERT].
    """
    pi_lines, pi_warns = pi_section()
    zuk_lines, zuk_warns = zuk_section(read_tail_rows(VITALS_PATH, ROWS_24H), now)
    guard_lines, guard_warns = guard_section(now)
    warns = pi_warns + zuk_warns + guard_warns
    status = "ALERT" if warns else "OK"
    parts = [f"[{status}] ZUK/Pi heartbeat {now:%Y-%m-%d %H:%M} UTC"]
    parts += [f"! {w}" for w in warns]
    parts += pi_lines + zuk_lines + guard_lines
    return "\n".join(parts)


def send_telegram(text: str) -> bool:
    """Send a Telegram message using credentials from the environment.

    Args:
        text: Message body.

    Returns:
        True if the message was sent, False otherwise.
    """
    token = os.environ.get(TG_TOKEN_ENV)
    chat_id = os.environ.get(TG_CHAT_ENV)
    if not token or not chat_id:
        logger.error("Telegram credentials not set in environment.")
        return False
    url = TELEGRAM_API_URL.format(token=token)
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=SEND_TIMEOUT_SECONDS):
            logger.info("heartbeat sent")
            return True
    except (urllib.error.URLError, OSError) as err:
        logger.error("Telegram send failed: %s", type(err).__name__)
        return False


def should_send(message: str, now: datetime, always: bool) -> bool:
    """Decide whether the heartbeat message must be sent.

    Args:
        message: The built message (starts with [OK] or [ALERT]).
        now: Current time (timezone-aware, UTC).
        always: True to force the send (--always).

    Returns:
        True for an alert, when forced, or on the optional weekly alive day.
    """
    if always or message.startswith("[ALERT]"):
        return True
    return ALIVE_WEEKDAY is not None and now.weekday() == ALIVE_WEEKDAY


def main(argv: list[str] | None = None) -> int:
    """Build and send the heartbeat.

    Args:
        argv: Optional argument list (defaults to sys.argv).

    Returns:
        0 if sent (or printed with --dry-run), 1 if delivery failed.
    """
    parser = argparse.ArgumentParser(description="Daily Pi/ZUK heartbeat.")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the message, do not send it"
    )
    parser.add_argument(
        "--always", action="store_true", help="send even without an alert"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    now = datetime.now(UTC)
    message = build_message(now)
    if args.dry_run:
        print(message)
        return 0
    if not should_send(message, now, args.always):
        logger.info("no alert, heartbeat not sent")
        return 0
    return 0 if send_telegram(message) else 1


if __name__ == "__main__":
    sys.exit(main())
