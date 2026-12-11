"""Unit test untuk validasi payload telemetry dan kalkulasi level air."""

from __future__ import annotations

import json
from typing import Any

import pytest

from hydroshield.models import (
    CommandValidationError,
    ControlCommand,
    MqttSnapshot,
    TelemetryPayload,
    TelemetryValidationError,
    actuator_targets_for_status,
    calculate_water_level_percent,
    parse_telemetry_payload,
)


def _valid_payload_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "jarak_cm": 42.5,
        "suhu": 29.4,
        "lembap": 71,
        "batas_bahaya": 30,
        "batas_siaga": 45,
        "status": "SIAGA",
        "pompa": False,
        "servo": 45,
        "buzzer": False,
        "kamera": False,
        "sensor_error": False,
        "uptime_ms": 123456,
    }
    base.update(overrides)
    return base


def test_parse_valid_telemetry_payload() -> None:
    """Payload valid sesuai contoh MQTT_CONTRACT.md harus berhasil di-parse."""
    raw = json.dumps(_valid_payload_dict())
    parsed = parse_telemetry_payload(raw)

    assert isinstance(parsed, TelemetryPayload)
    assert parsed.jarak_cm == 42.5
    assert parsed.suhu == 29.4
    assert parsed.lembap == 71.0
    assert parsed.status == "SIAGA"
    assert parsed.servo == 45
    assert parsed.is_sensor_error is False


def test_parse_valid_null_dht11_and_all_statuses() -> None:
    """Suhu dan lembap boleh null; semua status resmi harus diterima."""
    for status in ("AMAN", "SIAGA", "BAHAYA", "REC MANUAL"):
        raw = json.dumps(_valid_payload_dict(status=status, suhu=None, lembap=None))
        parsed = parse_telemetry_payload(raw)
        assert parsed.status == status
        assert parsed.suhu is None
        assert parsed.lembap is None


@pytest.mark.parametrize(
    "raw_payload",
    [
        b"\xff\xfe",
        "bukan json",
        "[1, 2, 3]",
        json.dumps({"jarak_cm": 10.0}),
    ],
)
def test_parse_rejects_malformed_or_incomplete_payload(raw_payload: str | bytes) -> None:
    """Payload rusak atau tidak lengkap harus melempar TelemetryValidationError."""
    with pytest.raises(TelemetryValidationError):
        parse_telemetry_payload(raw_payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "PANIK"},
        {"servo": 30},
        {"servo": True},
        {"jarak_cm": -1.0},
        {"jarak_cm": True},
        {"jarak_cm": None},
        {"lembap": 105},
        {"batas_bahaya": 0},
        {"batas_siaga": False},
        {"pompa": "true"},
        {"buzzer": 1},
        {"kamera": 0},
        {"sensor_error": "no"},
        {"uptime_ms": -5},
    ],
)
def test_parse_rejects_invalid_field_values(overrides: dict[str, Any]) -> None:
    """Nilai field di luar kontrak MQTT_CONTRACT.md harus ditolak."""
    raw = json.dumps(_valid_payload_dict(**overrides))
    with pytest.raises(TelemetryValidationError):
        parse_telemetry_payload(raw)


def test_jarak_999_treated_as_sensor_error_and_level_not_calculated() -> None:
    """Jarak >= 999 wajib diperlakukan sebagai sensor error dan level tidak dihitung."""
    parsed = parse_telemetry_payload(
        json.dumps(_valid_payload_dict(jarak_cm=999, sensor_error=False))
    )
    assert parsed.is_sensor_error is True
    assert calculate_water_level_percent(parsed, tinggi_tandon_cm=120.0) is None


def test_calculate_water_level_percent_clamped() -> None:
    """Rumus level air harus mengikuti clamp((TINGGI_TANDON_CM - jarak) / TINGGI * 100, 0, 100)."""
    normal = parse_telemetry_payload(json.dumps(_valid_payload_dict(jarak_cm=30.0)))
    assert calculate_water_level_percent(normal, tinggi_tandon_cm=120.0) == pytest.approx(75.0)

    empty = parse_telemetry_payload(json.dumps(_valid_payload_dict(jarak_cm=150.0)))
    assert calculate_water_level_percent(empty, tinggi_tandon_cm=120.0) == 0.0

    full = parse_telemetry_payload(json.dumps(_valid_payload_dict(jarak_cm=0.0)))
    assert calculate_water_level_percent(full, tinggi_tandon_cm=120.0) == 100.0


def test_snapshot_stale_detection() -> None:
    """Deteksi data basi aktif hanya jika sudah ada telemetry dan melewati STALE_TIMEOUT_S."""
    never_received = MqttSnapshot(
        broker_connected=True,
        broker_error=None,
        device_status="online",
        device_status_updated_at=None,
        latest_telemetry=None,
        last_telemetry_at=None,
        last_telemetry_monotonic=None,
        invalid_payload_count=0,
        total_messages_received=0,
    )
    assert never_received.is_data_stale(now_monotonic=100.0, stale_timeout_s=5.0) is False

    fresh = MqttSnapshot(
        broker_connected=True,
        broker_error=None,
        device_status="online",
        device_status_updated_at=None,
        latest_telemetry=None,
        last_telemetry_at=None,
        last_telemetry_monotonic=97.0,
        invalid_payload_count=0,
        total_messages_received=1,
    )
    assert fresh.is_data_stale(now_monotonic=100.0, stale_timeout_s=5.0) is False
    assert fresh.is_data_stale(now_monotonic=103.0, stale_timeout_s=5.0) is True


def test_control_command_validation_and_ai_targets() -> None:
    """ControlCommand harus mematuhi aturan cmd pada MQTT_CONTRACT.md."""
    cmd = ControlCommand(mode="manual", pompa=True, servo=90, buzzer=False)
    assert cmd.to_payload_dict() == {
        "mode": "manual",
        "pompa": True,
        "servo": 90,
        "buzzer": False,
    }

    assert ControlCommand(batas_bahaya=35).to_json() == '{"batas_bahaya":35}'
    assert actuator_targets_for_status("BAHAYA").pompa is True
    assert actuator_targets_for_status("SIAGA").servo == 45
    assert actuator_targets_for_status("AMAN").servo == 0

    with pytest.raises(CommandValidationError):
        ControlCommand().to_payload_dict()
    with pytest.raises(CommandValidationError):
        ControlCommand(mode="invalid").to_payload_dict()
    with pytest.raises(CommandValidationError):
        ControlCommand(servo=30).to_payload_dict()
    with pytest.raises(CommandValidationError):
        ControlCommand(batas_bahaya=120).to_payload_dict()
