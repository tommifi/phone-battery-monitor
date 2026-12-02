"""Tests for the heartbeat message builder and its warning rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import zuk_heartbeat as zh

NOW = datetime(2026, 11, 29, 18, 30, tzinfo=UTC)
UPS_OK = "4.188V 101.9% charging=disabled ac=ok in=5.00V 6.5W"


def make_row(**overrides: str) -> dict[str, str]:
    """Build a healthy vitals row, optionally overriding some fields."""
    row = {
        "timestamp_utc": "2026-11-29T18:20:00+00:00",
        "adb_ok": "1",
        "level_pct": "48",
        "status": "3",
        "usb_powered": "false",
        "wakefulness": "Awake",
        "healthd_pct": "",
        "phone_uptime_s": "39600",
    }
    row.update(overrides)
    return row


def test_to_float() -> None:
    """Numeric text converts; empty or invalid text gives None."""
    assert zh.to_float("1.5") == 1.5
    assert zh.to_float("") is None
    assert zh.to_float("abc") is None


def test_ups_ok() -> None:
    """A healthy UPS line gives no warnings."""
    assert zh.ups_warnings(UPS_OK) == []


def test_ups_low_voltage() -> None:
    """A cell below the threshold is reported with its voltage."""
    warns = zh.ups_warnings("3.100V 10.0% charging=enabled ac=ok")
    assert len(warns) == 1
    assert "3.10" in warns[0]


def test_ups_mains_and_missing() -> None:
    """Missing ac=ok and a missing journal line are both reported."""
    assert any("mains" in w for w in zh.ups_warnings("4.1V ac=lost"))
    assert zh.ups_warnings("none") == ["no UPS log line in the last hour"]


@pytest.mark.parametrize(
    ("level", "usb", "expected"),
    [
        (48.0, "false", 0),
        (48.0, "true", 0),
        (30.0, "false", 1),
        (90.0, "true", 1),
        (90.0, "false", 0),
        (30.0, "true", 0),
        (None, "false", 0),
    ],
)
def test_port_warnings(level: float | None, usb: str, expected: int) -> None:
    """Only a port state that contradicts the 40-80% window is flagged."""
    assert len(zh.port_warnings(level, usb)) == expected


def test_zuk_section_healthy() -> None:
    """A fresh, reachable, healthy row yields no warnings."""
    lines, warns = zh.zuk_section([make_row()], NOW)
    assert warns == []
    assert lines[0].startswith("ZUK: level 48%")


def test_zuk_section_empty() -> None:
    """No rows gives a single no-data warning."""
    _, warns = zh.zuk_section([], NOW)
    assert warns == ["no vitals data in CSV"]


def test_zuk_section_unreachable_and_stale() -> None:
    """A failed ADB read and an old timestamp are both reported."""
    row = make_row(adb_ok="0", timestamp_utc="2026-11-29T15:00:00+00:00")
    _, warns = zh.zuk_section([row], NOW)
    assert any("unreachable" in w for w in warns)
    assert any("stale" in w for w in warns)


def test_zuk_section_low_level_and_healthd() -> None:
    """A low level and a high healthd are reported."""
    row = make_row(level_pct="20", healthd_pct="55")
    _, warns = zh.zuk_section([row], NOW)
    assert any("low" in w for w in warns)
    assert any("healthd" in w for w in warns)


def test_build_message_ok_and_alert(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first line is [OK] without warnings and [ALERT] with them."""
    monkeypatch.setattr(zh, "read_tail_rows", lambda path, count: [make_row()])
    monkeypatch.setattr(zh, "pi_section", lambda: (["Pi: up 1 d"], []))
    assert zh.build_message(NOW).startswith("[OK]")
    monkeypatch.setattr(zh, "pi_section", lambda: ([], ["service x=failed"]))
    message = zh.build_message(NOW)
    assert message.startswith("[ALERT]")
    assert "! service x=failed" in message


def test_guard_section_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """No guard decisions give a warning."""
    monkeypatch.setattr(zh, "read_tail_rows", lambda path, count: [])
    _, warns = zh.guard_section(NOW)
    assert warns == ["reboot guard has no decisions"]


def test_guard_section_fresh_and_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fresh decisions give no warning and count triggers; old ones warn."""
    fresh = {
        "timestamp_utc": (NOW - timedelta(minutes=10)).isoformat(),
        "decision": "skip",
        "reason": "outside_window",
    }
    trigger = dict(fresh, decision="would_reboot")
    monkeypatch.setattr(zh, "read_tail_rows", lambda path, count: [trigger, fresh])
    lines, warns = zh.guard_section(NOW)
    assert warns == []
    assert "1 trigger" in lines[0]
    old = dict(fresh, timestamp_utc=(NOW - timedelta(hours=3)).isoformat())
    monkeypatch.setattr(zh, "read_tail_rows", lambda path, count: [old])
    assert any("stale" in w for w in zh.guard_section(NOW)[1])


def test_should_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """Alerts and forced sends go out; OK goes out only on the alive day."""
    monkeypatch.setattr(zh, "ALIVE_WEEKDAY", None)
    assert zh.should_send("[ALERT] x", NOW, False) is True
    assert zh.should_send("[OK] x", NOW, False) is False
    assert zh.should_send("[OK] x", NOW, True) is True
    monkeypatch.setattr(zh, "ALIVE_WEEKDAY", NOW.weekday())
    assert zh.should_send("[OK] x", NOW, False) is True


def test_main_silent_when_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() sends nothing for [OK] and sends the message for [ALERT]."""
    sent: list[str] = []

    def fake_send(text: str) -> bool:
        """Record a Telegram send."""
        sent.append(text)
        return True

    monkeypatch.setattr(zh, "ALIVE_WEEKDAY", None)
    monkeypatch.setattr(zh, "send_telegram", fake_send)
    monkeypatch.setattr(zh, "build_message", lambda now: "[OK] fine")
    assert zh.main([]) == 0
    assert sent == []
    monkeypatch.setattr(zh, "build_message", lambda now: "[ALERT] bad")
    assert zh.main([]) == 0
    assert sent == ["[ALERT] bad"]
