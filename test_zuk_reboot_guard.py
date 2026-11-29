"""Tests for the reboot guard decision logic and its 24 h state file."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import zuk_reboot_guard as rg

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
NIGHT_HOUR = 4


def make_row(**overrides: str) -> dict[str, str]:
    """Build a row that satisfies every reboot condition."""
    row = {
        "timestamp_utc": (NOW - timedelta(minutes=10)).isoformat(),
        "adb_ok": "1",
        "healthd_pct": "80",
        "phone_uptime_s": str(3 * 86400),
        "level_pct": "20",
        "usb_powered": "true",
    }
    row.update(overrides)
    return row


def test_all_conditions_met() -> None:
    """Every condition true gives a reboot decision."""
    rows = [make_row(), make_row()]
    assert rg.decide(rows, NOW, NIGHT_HOUR, None) == (True, "conditions_met")


def test_outside_window() -> None:
    """Outside 03:00-05:00 never reboots."""
    rows = [make_row(), make_row()]
    assert rg.decide(rows, NOW, 12, None) == (False, "outside_window")


def test_needs_two_rows() -> None:
    """A single row is not enough evidence."""
    assert rg.decide([make_row()], NOW, NIGHT_HOUR, None) == (
        False,
        "not_enough_rows",
    )


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"adb_ok": "0"}, "adb_not_ok"),
        ({"healthd_pct": ""}, "healthd_not_high"),
        ({"healthd_pct": "40"}, "healthd_not_high"),
        ({"phone_uptime_s": "3600"}, "uptime_too_short"),
        ({"level_pct": "8"}, "level_too_low"),
        ({"level_pct": ""}, "level_too_low"),
        ({"usb_powered": "false"}, "port_off"),
    ],
)
def test_single_condition_fails(overrides: dict[str, str], reason: str) -> None:
    """Each failed condition blocks the reboot and is named in the reason."""
    rows = [make_row(), make_row(**overrides)]
    assert rg.decide(rows, NOW, NIGHT_HOUR, None) == (False, reason)


def test_one_high_reading_is_not_enough() -> None:
    """A single healthd spike followed by a low reading does not trigger."""
    rows = [make_row(), make_row(healthd_pct="")]
    assert rg.decide(rows, NOW, NIGHT_HOUR, None)[0] is False


def test_stale_rows() -> None:
    """Old rows block the reboot, as the logger may be down."""
    old = (NOW - timedelta(hours=2)).isoformat()
    rows = [make_row(), make_row(timestamp_utc=old)]
    assert rg.decide(rows, NOW, NIGHT_HOUR, None) == (False, "stale_rows")


def test_cooldown() -> None:
    """A reboot less than 24 h ago blocks a new one; older allows it."""
    rows = [make_row(), make_row()]
    recent = NOW - timedelta(hours=5)
    assert rg.decide(rows, NOW, NIGHT_HOUR, recent) == (False, "cooldown")
    old = NOW - timedelta(hours=30)
    assert rg.decide(rows, NOW, NIGHT_HOUR, old)[0] is True


def test_state_file_roundtrip(tmp_path: Path) -> None:
    """The reboot time survives a save/load; a missing file gives None."""
    path = tmp_path / "sub" / "state.json"
    assert rg.load_last_reboot(path) is None
    rg.save_last_reboot(path, NOW)
    assert rg.load_last_reboot(path) == NOW


def test_main_dry_run_never_reboots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without --execute no reboot and no Telegram message are triggered."""
    calls: list[str] = []
    monkeypatch.setattr(rg, "DECISIONS_PATH", tmp_path / "d.csv")
    monkeypatch.setattr(rg, "STATE_PATH", tmp_path / "s.json")
    monkeypatch.setattr(rg, "read_tail_rows", lambda p, c: [make_row(), make_row()])
    monkeypatch.setattr(rg, "decide", lambda *a: (True, "conditions_met"))

    def fake_reboot() -> bool:
        """Record a reboot call."""
        calls.append("reboot")
        return True

    def fake_send(text: str) -> bool:
        """Record a Telegram call."""
        calls.append("tg")
        return True

    monkeypatch.setattr(rg, "reboot_phone", fake_reboot)
    monkeypatch.setattr(rg, "send_telegram", fake_send)
    assert rg.main([]) == 0
    assert calls == []
    assert "would_reboot" in (tmp_path / "d.csv").read_text(encoding="utf-8")
    assert not (tmp_path / "s.json").exists()
