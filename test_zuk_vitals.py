"""Tests for zuk_vitals parsers and the never-raise behaviour of main()."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

import zuk_vitals as zv

BATTERY = (
    "Current Battery Service state:\n"
    "  AC powered: false\n"
    "  USB powered: true\n"
    "  status: 2\n"
    "  level: 29\n"
    "  temperature: 335\n"
    "  Charge counter: 983082\n"
)
CPU = (
    "Load: 3.74 / 3.6 / 3.54\n"
    "CPU usage from 1ms to 2ms ago:\n"
    "  45% 3477/com.instagram.android: 30% user + 15% kernel\n"
    "  22% 100/zygote64: 1% user + 21% kernel\n"
    "  13% 200/logd: 1% user + 12% kernel\n"
    "  0.3% 575/healthd: 0% user + 0.2% kernel\n"
)


def build_raw(cpu: str = CPU) -> str:
    """Build a fake combined adb output with all five sections."""
    mark = zv.SECTION_MARK
    return (
        f"38348.39 1000.00\r\n{mark}\n6.14 5.93 5.32 3/900 12345\n{mark}\n"
        f"{BATTERY}{mark}\n  mWakefulness=Awake\n{mark}\n{cpu}"
    )


def test_parse_key() -> None:
    """Keys are found case-insensitively; missing keys give an empty string."""
    assert zv.parse_key(BATTERY, "level") == "29"
    assert zv.parse_key(BATTERY, "USB powered") == "true"
    assert zv.parse_key(BATTERY, "nothing") == ""


def test_parse_cpu_with_healthd() -> None:
    """healthd percent and the top three processes are extracted."""
    healthd, top = zv.parse_cpu(CPU)
    assert healthd == "0.3"
    assert top == ["45 com.instagram.android", "22 zygote64", "13 logd"]


def test_parse_cpu_without_healthd() -> None:
    """A missing healthd gives an empty string and top is padded to three."""
    healthd, top = zv.parse_cpu("  5% 10/foo: 1% user + 4% kernel\n")
    assert healthd == ""
    assert top == ["5 foo", "", ""]


def test_parse_phone() -> None:
    """All sections are mapped to the expected CSV fields."""
    fields = zv.parse_phone(build_raw())
    assert fields["phone_uptime_s"] == "38348.39"
    assert (fields["load_1m"], fields["load_5m"], fields["load_15m"]) == (
        "6.14",
        "5.93",
        "5.32",
    )
    assert fields["level_pct"] == "29"
    assert fields["usb_powered"] == "true"
    assert fields["charge_counter_uah"] == "983082"
    assert fields["wakefulness"] == "Awake"
    assert fields["healthd_pct"] == "0.3"


def test_parse_phone_truncated() -> None:
    """A truncated output never raises and leaves fields empty."""
    fields = zv.parse_phone("12.0 5.0")
    assert fields["phone_uptime_s"] == "12.0"
    assert fields["level_pct"] == ""
    assert fields["top1"] == ""


def test_append_row_header_once(tmp_path: Path) -> None:
    """The header is written only when the file is created."""
    path = tmp_path / "v.csv"
    row = dict.fromkeys(zv.FIELDS, "x")
    zv.append_row(path, row)
    zv.append_row(path, row)
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == zv.FIELDS
    assert len(rows) == 3


def test_main_adb_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """If adb fails, main() still returns 0 and writes an adb_ok=0 row."""
    out = tmp_path / "v.csv"
    monkeypatch.setattr(zv, "OUTPUT_PATH", out)
    monkeypatch.setattr(zv, "run_remote", lambda: None)
    monkeypatch.setattr(
        zv, "read_pi", lambda: {"pi_uptime_s": "1", "pi_cpu_temp_mc": "2"}
    )
    assert zv.main() == 0
    with out.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["adb_ok"] == "0"
    assert row["level_pct"] == ""
    assert row["pi_uptime_s"] == "1"
