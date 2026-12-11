"""Unit test untuk helper UI tema dan logika simulator ESP32."""

from __future__ import annotations

from simulator.esp32_sim import (
    SimStep,
    SimulatorControlState,
    build_telemetry_dict,
    get_scenario_steps,
)

from hydroshield.models import parse_telemetry_payload
from hydroshield.ui.components import compute_gauge_steps, format_uptime
from hydroshield.ui.theme import get_status_style


def test_format_uptime() -> None:
    """Format uptime milidetik ke string jam/menit/detik."""
    assert format_uptime(9_000) == "9d"
    assert format_uptime(65_000) == "1m 05d"
    assert format_uptime(3_665_000) == "1j 01m 05d"


def test_get_status_style_prioritizes_sensor_error() -> None:
    """Status sensor_error harus mengembalikan gaya SENSOR ERROR walau status AMAN."""
    style = get_status_style("AMAN", is_sensor_error=True)
    assert style.label == "SENSOR ERROR"
    assert get_status_style("BAHAYA").label == "BAHAYA"
    assert get_status_style(None).label == "MENUNGGU DATA"


def test_simulator_payloads_match_contract() -> None:
    """Semua langkah skenario simulator harus lolos parser kontrak telemetry."""
    for scenario in ("cycle", "aman", "siaga", "bahaya", "rec_manual", "sensor_error"):
        for step in get_scenario_steps(scenario, batas_bahaya=30):
            payload = build_telemetry_dict(step, uptime_ms=1000)
            import json

            parsed = parse_telemetry_payload(json.dumps(payload))
            assert parsed.batas_siaga == 45

    bahaya_payload = build_telemetry_dict(
        SimStep(jarak_cm=20.0, suhu=30.0, lembap=80.0, batas_bahaya=30),
        uptime_ms=2000,
    )
    assert bahaya_payload["status"] == "BAHAYA"
    assert bahaya_payload["pompa"] is True
    assert bahaya_payload["servo"] == 90
    assert bahaya_payload["buzzer"] is True
    assert bahaya_payload["kamera"] is True


def test_compute_gauge_steps_aligns_with_thresholds() -> None:
    """Zona warna gauge harus mengikuti batas_siaga dan batas_bahaya aktif."""
    import json

    payload = build_telemetry_dict(
        SimStep(jarak_cm=60.0, suhu=28.0, lembap=70.0, batas_bahaya=30),
        uptime_ms=1000,
    )
    telemetry = parse_telemetry_payload(json.dumps(payload))
    steps = compute_gauge_steps(telemetry, tinggi_tandon_cm=120.0)

    assert steps[0]["range"] == [0, 62.5]
    assert steps[1]["range"] == [62.5, 75.0]
    assert steps[2]["range"] == [75.0, 100]


def test_simulator_applies_cmd_override() -> None:
    """Simulator harus menerapkan mode manual dan override batas_bahaya dari cmd."""
    ctrl = SimulatorControlState()
    ctrl.apply_cmd(b'{"mode":"manual","pompa":true,"servo":90,"buzzer":true,"batas_bahaya":40}')
    payload = build_telemetry_dict(
        SimStep(jarak_cm=80.0, suhu=28.0, lembap=65.0, batas_bahaya=30),
        uptime_ms=1000,
        control=ctrl,
    )
    assert payload["batas_bahaya"] == 40
    assert payload["batas_siaga"] == 55
    assert payload["pompa"] is True
    assert payload["servo"] == 90
    assert payload["buzzer"] is True

    ctrl.apply_cmd(b'{"mode":"auto"}')
    auto_payload = build_telemetry_dict(
        SimStep(jarak_cm=80.0, suhu=28.0, lembap=65.0, batas_bahaya=30),
        uptime_ms=2000,
        control=ctrl,
    )
    assert auto_payload["batas_bahaya"] == 30
    assert auto_payload["pompa"] is False
