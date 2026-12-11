"""Unit test untuk modul konfigurasi HYDROSHIELD."""

from __future__ import annotations

import pytest

from hydroshield.config import load_settings


def test_load_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pastikan nilai default termuat benar saat env var tidak disetel."""
    for key in (
        "MQTT_BROKER_HOST",
        "MQTT_BROKER_PORT",
        "MQTT_USERNAME",
        "MQTT_PASSWORD",
        "MQTT_TOPIC_PREFIX",
        "MQTT_DEVICE_ID",
        "MQTT_CLIENT_ID_PREFIX",
        "TINGGI_TANDON_CM",
        "STALE_TIMEOUT_S",
        "LOG_LEVEL",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = load_settings(load_env_file=False)

    assert settings.mqtt_broker_host == "broker.hivemq.com"
    assert settings.mqtt_broker_port == 1883
    assert settings.mqtt_username is None
    assert settings.mqtt_password is None
    assert settings.mqtt_topic_prefix == "hydroshield/firman"
    assert settings.mqtt_device_id == "esp32-01"
    assert settings.tinggi_tandon_cm == 120.0
    assert settings.stale_timeout_s == 5.0
    assert settings.telemetry_topic == "hydroshield/firman/esp32-01/telemetry"
    assert settings.status_topic == "hydroshield/firman/esp32-01/status"
    assert settings.cmd_topic == "hydroshield/firman/esp32-01/cmd"


def test_load_settings_strips_slashes_and_reads_custom_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pastikan prefix dan device_id dibersihkan dari slash berlebih."""
    monkeypatch.setenv("MQTT_BROKER_HOST", "localhost")
    monkeypatch.setenv("MQTT_BROKER_PORT", "1884")
    monkeypatch.setenv("MQTT_TOPIC_PREFIX", "/hydroshield/tim-a/")
    monkeypatch.setenv("MQTT_DEVICE_ID", "/esp32-02/")
    monkeypatch.setenv("TINGGI_TANDON_CM", "150")
    monkeypatch.setenv("STALE_TIMEOUT_S", "8.5")

    settings = load_settings(load_env_file=False)

    assert settings.mqtt_broker_host == "localhost"
    assert settings.mqtt_broker_port == 1884
    assert settings.telemetry_topic == "hydroshield/tim-a/esp32-02/telemetry"
    assert settings.tinggi_tandon_cm == 150.0
    assert settings.stale_timeout_s == 8.5


@pytest.mark.parametrize(
    ("env_key", "env_val"),
    [
        ("MQTT_BROKER_HOST", "   "),
        ("MQTT_BROKER_PORT", "abc"),
        ("MQTT_BROKER_PORT", "70000"),
        ("MQTT_TOPIC_PREFIX", "///"),
        ("MQTT_DEVICE_ID", ""),
        ("TINGGI_TANDON_CM", "0"),
        ("TINGGI_TANDON_CM", "-10"),
        ("STALE_TIMEOUT_S", "0"),
        ("STALE_TIMEOUT_S", "bukan-angka"),
    ],
)
def test_load_settings_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    env_key: str,
    env_val: str,
) -> None:
    """Pastikan nilai konfigurasi yang tidak valid melempar ValueError."""
    monkeypatch.setenv(env_key, env_val)
    with pytest.raises(ValueError):
        load_settings(load_env_file=False)
