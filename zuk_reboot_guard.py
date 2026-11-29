"""Conditional nightly reboot of the ZUK phone (dry-run by default).

Reads the last two rows of zuk_vitals.csv and decides whether the healthd
drain is present. Without --execute it only logs what it would do. With
--execute it reboots over ADB Wi-Fi, records the time in a state file BEFORE
rebooting (so a crash cannot cause a second reboot) and sends a Telegram
message. Reboot conditions are all required at once.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zuk_heartbeat import read_tail_rows, send_telegram, to_float

ADB_PATH = Path("/usr/bin/adb")
ADB_SERIAL = "192.168.100.115:5555"
ADB_TIMEOUT_SECONDS = 30
VITALS_PATH = Path.home() / "zuk_vitals.csv"
DECISIONS_PATH = Path.home() / "zuk_reboot_guard.csv"
STATE_PATH = Path.home() / ".local/state/zuk-reboot-guard.json"
WINDOW_START_HOUR = 3
WINDOW_END_HOUR = 5
HEALTHD_MIN_PCT = 40.0
MIN_PHONE_UPTIME_S = 24 * 3600
MIN_LEVEL_PCT = 10.0
COOLDOWN = timedelta(hours=24)
MAX_ROW_AGE = timedelta(minutes=45)
FIELDS = [
    "timestamp_utc",
    "decision",
    "reason",
    "healthd_last",
    "level_pct",
    "phone_uptime_s",
    "executed",
]

logger = logging.getLogger("zuk_reboot_guard")


def decide(
    rows: list[dict[str, str]],
    now: datetime,
    local_hour: int,
    last_reboot: datetime | None,
) -> tuple[bool, str]:
    """Decide whether the ZUK should be rebooted now.

    Args:
        rows: Most recent rows of zuk_vitals.csv (oldest first).
        now: Current time (timezone-aware, UTC).
        local_hour: Current hour of day on the Pi (0-23).
        last_reboot: Time of the last guard-initiated reboot, if any.

    Returns:
        Tuple (reboot, reason). The reason names the first failed condition,
        or "conditions_met" when every condition holds.
    """
    if not WINDOW_START_HOUR <= local_hour < WINDOW_END_HOUR:
        return False, "outside_window"
    if len(rows) < 2:
        return False, "not_enough_rows"
    last = rows[-2:]
    if any(r.get("adb_ok") != "1" for r in last):
        return False, "adb_not_ok"
    try:
        stamp = datetime.fromisoformat(last[-1]["timestamp_utc"])
    except (KeyError, ValueError):
        return False, "bad_timestamp"
    if now - stamp > MAX_ROW_AGE:
        return False, "stale_rows"
    healthd = [to_float(r.get("healthd_pct", "")) for r in last]
    if any(h is None or h <= HEALTHD_MIN_PCT for h in healthd):
        return False, "healthd_not_high"
    uptime = to_float(last[-1].get("phone_uptime_s", ""))
    if uptime is None or uptime < MIN_PHONE_UPTIME_S:
        return False, "uptime_too_short"
    level = to_float(last[-1].get("level_pct", ""))
    if level is None or level <= MIN_LEVEL_PCT:
        return False, "level_too_low"
    if last[-1].get("usb_powered") != "true":
        return False, "port_off"
    if last_reboot is not None and now - last_reboot < COOLDOWN:
        return False, "cooldown"
    return True, "conditions_met"


def load_last_reboot(path: Path) -> datetime | None:
    """Read the time of the last guard-initiated reboot.

    Args:
        path: State file path.

    Returns:
        The stored time, or None if the file is missing or unreadable.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return datetime.fromisoformat(data["last_reboot_utc"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_last_reboot(path: Path, when: datetime) -> None:
    """Persist the time of a reboot so the 24 h cap survives restarts.

    Args:
        path: State file path (parent directories are created).
        when: Reboot time (timezone-aware).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last_reboot_utc": when.isoformat()}), encoding="utf-8")


def reboot_phone() -> bool:
    """Reboot the phone with adb over Wi-Fi.

    Returns:
        True if the adb command succeeded, False otherwise.
    """
    cmd = [str(ADB_PATH), "-s", ADB_SERIAL, "reboot"]
    try:
        subprocess.run(
            cmd, capture_output=True, timeout=ADB_TIMEOUT_SECONDS, check=True
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as err:
        logger.error("adb reboot failed: %s", type(err).__name__)
        return False
    return True


def log_decision(path: Path, row: dict[str, str]) -> None:
    """Append one decision row, writing the header if the file is new.

    Args:
        path: CSV path.
        row: Mapping with all FIELDS keys.
    """
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def main(argv: list[str] | None = None) -> int:
    """Evaluate the reboot conditions and act only if --execute is given.

    Args:
        argv: Optional argument list (defaults to sys.argv).

    Returns:
        Always 0, so the timer unit never reports a failure.
    """
    parser = argparse.ArgumentParser(description="Conditional ZUK reboot guard.")
    parser.add_argument("--execute", action="store_true", help="really reboot")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    now = datetime.now(UTC)
    rows = read_tail_rows(VITALS_PATH, 2)
    go, reason = decide(rows, now, now.astimezone().hour, load_last_reboot(STATE_PATH))
    last = rows[-1] if rows else {}
    executed = False
    decision = "skip"
    if go and args.execute:
        decision = "reboot"
        save_last_reboot(STATE_PATH, now)
        executed = reboot_phone()
        send_telegram(
            f"[ACTION] ZUK reboot by guard (adb ok={executed}): "
            f"healthd {last.get('healthd_pct')}%, "
            f"level {last.get('level_pct')}%, "
            f"up {last.get('phone_uptime_s')} s"
        )
    elif go:
        decision = "would_reboot"
        logger.info("DRY-RUN: would reboot the ZUK")
    log_decision(
        DECISIONS_PATH,
        {
            "timestamp_utc": now.isoformat(timespec="seconds"),
            "decision": decision,
            "reason": reason,
            "healthd_last": last.get("healthd_pct", ""),
            "level_pct": last.get("level_pct", ""),
            "phone_uptime_s": last.get("phone_uptime_s", ""),
            "executed": "1" if executed else "0",
        },
    )
    logger.info("decision=%s reason=%s", decision, reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
