"""Read-only vitals logger for the ZUK phone, reading over ADB Wi-Fi only.

One CSV row per run, timestamps in UTC ISO 8601 so rows can be joined with
zuk_health_log.csv. A failed read writes a row with empty fields and never
raises, so a flaky link cannot break the timer that runs this script.
"""

from __future__ import annotations

import csv
import logging
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ADB_PATH = Path("/usr/bin/adb")
ADB_SERIAL = "192.168.100.115:5555"
ADB_TIMEOUT_SECONDS = 30
OUTPUT_PATH = Path.home() / "zuk_vitals.csv"
THERMAL_PATH = Path("/sys/class/thermal/thermal_zone0/temp")
SECTION_MARK = "@@SECTION@@"
REMOTE_COMMAND = (
    f"cat /proc/uptime; echo {SECTION_MARK}; "
    f"cat /proc/loadavg; echo {SECTION_MARK}; "
    f"dumpsys battery; echo {SECTION_MARK}; "
    f"dumpsys power | grep -a mWakefulness=; echo {SECTION_MARK}; "
    "dumpsys cpuinfo | head -14"
)
CPU_LINE_RE = re.compile(r"^\s*([\d.]+)%\s+\d+/(\S+?):", re.MULTILINE)
FIELDS = [
    "timestamp_utc",
    "adb_ok",
    "phone_uptime_s",
    "load_1m",
    "load_5m",
    "load_15m",
    "level_pct",
    "status",
    "usb_powered",
    "charge_counter_uah",
    "battery_temp_dc",
    "wakefulness",
    "healthd_pct",
    "top1",
    "top2",
    "top3",
    "pi_uptime_s",
    "pi_cpu_temp_mc",
]

logger = logging.getLogger("zuk_vitals")


def run_remote() -> str | None:
    """Run the combined read-only command on the phone.

    Returns:
        The raw stdout, or None if adb failed or timed out.
    """
    cmd = [str(ADB_PATH), "-s", ADB_SERIAL, "shell", REMOTE_COMMAND]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=ADB_TIMEOUT_SECONDS,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as err:
        logger.error("adb read failed: %s", type(err).__name__)
        return None
    return result.stdout


def parse_key(text: str, key: str) -> str:
    """Return the value of a 'key: value' line, or an empty string.

    Args:
        text: Text to search (for example dumpsys battery output).
        key: Line key, matched at the start of a line, case-insensitive.

    Returns:
        The first whitespace-delimited token after the colon, or "".
    """
    match = re.search(
        rf"^\s*{re.escape(key)}:\s*(\S+)", text, re.MULTILINE | re.IGNORECASE
    )
    return match.group(1) if match else ""


def parse_cpu(text: str) -> tuple[str, list[str]]:
    """Extract healthd CPU percent and the top three processes.

    Args:
        text: Output of dumpsys cpuinfo (first lines).

    Returns:
        Tuple of healthd percent ("" if not listed) and three "pct name" items.
    """
    entries = CPU_LINE_RE.findall(text)
    healthd = next((pct for pct, name in entries if name == "healthd"), "")
    top = [f"{pct} {name}" for pct, name in entries[:3]]
    top += [""] * (3 - len(top))
    return healthd, top


def parse_phone(raw: str) -> dict[str, str]:
    """Turn the combined adb output into CSV fields.

    Args:
        raw: Stdout of REMOTE_COMMAND, sections separated by SECTION_MARK.

    Returns:
        Mapping of field name to string value; missing data is "".
    """
    parts = [p.strip() for p in raw.replace("\r", "").split(SECTION_MARK)]
    parts += [""] * (5 - len(parts))
    uptime, load, battery, power, cpu = parts[:5]
    loads = (load.split() + ["", "", ""])[:3]
    healthd, top = parse_cpu(cpu)
    wake = power.split("=", 1)[1].strip() if "=" in power else ""
    return {
        "phone_uptime_s": uptime.split()[0] if uptime else "",
        "load_1m": loads[0],
        "load_5m": loads[1],
        "load_15m": loads[2],
        "level_pct": parse_key(battery, "level"),
        "status": parse_key(battery, "status"),
        "usb_powered": parse_key(battery, "USB powered"),
        "charge_counter_uah": parse_key(battery, "Charge counter"),
        "battery_temp_dc": parse_key(battery, "temperature"),
        "wakefulness": wake,
        "healthd_pct": healthd,
        "top1": top[0],
        "top2": top[1],
        "top3": top[2],
    }


def read_pi() -> dict[str, str]:
    """Read Pi uptime and CPU temperature from /proc and /sys.

    Returns:
        Mapping with pi_uptime_s and pi_cpu_temp_mc ("" on failure).
    """
    out = {"pi_uptime_s": "", "pi_cpu_temp_mc": ""}
    try:
        out["pi_uptime_s"] = Path("/proc/uptime").read_text().split()[0]
        out["pi_cpu_temp_mc"] = THERMAL_PATH.read_text().strip()
    except OSError as err:
        logger.error("Pi read failed: %s", type(err).__name__)
    return out


def append_row(path: Path, row: dict[str, str]) -> None:
    """Append one row to the CSV, writing the header if the file is new.

    Args:
        path: CSV file path.
        row: Mapping with all FIELDS keys.
    """
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def main() -> int:
    """Collect one sample and append it to the CSV.

    Returns:
        Always 0, so a failed read never marks the timer unit as failed.
    """
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    row = dict.fromkeys(FIELDS, "")
    row["timestamp_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    raw = run_remote()
    row["adb_ok"] = "1" if raw else "0"
    if raw:
        row.update(parse_phone(raw))
    row.update(read_pi())
    append_row(OUTPUT_PATH, row)
    logger.info("row written: adb_ok=%s level=%s", row["adb_ok"], row["level_pct"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
