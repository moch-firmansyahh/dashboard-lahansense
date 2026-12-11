"""Unit test untuk MqttService tanpa bergantung pada broker eksternal."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import pytest

from hydroshield.config import load_settings
from hydroshield.ml.pipeline import generate_baseline_demo_dataset, train_and_evaluate
from hydroshield.models import ControlCommand
from hydroshield.mqtt_service import MqttService


class _FakeReasonCode:
    def __init__(self, value: int, *, is_failure: bool = False) -> None:
        self._value = value
        self.is_failure = is_failure

    def __str__(self) -> str:
        return f"RC({self._value})"


@dataclass
class _FakeMessage:
    topic: str
    payload: bytes


class _FakeMqttClient:
    def __init__(self) -> None:
        self.on_connect: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None
        self.connect_calls: list[tuple[str, int, int]] = []
        self.loop_start_calls = 0
        self.loop_stop_calls = 0
        self.disconnect_calls = 0
        self.subscriptions: list[tuple[str, int]] = []
        self.published: list[tuple[str, str, int, bool]] = []
        self.reconnect_delay_calls: list[tuple[int, int]] = []
        self.raise_on_connect = False

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.username = username
        self.password = password

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        self.reconnect_delay_calls.append((min_delay, max_delay))

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        if self.raise_on_connect:
            raise OSError("Broker tidak terjangkau")
        self.connect_calls.append((host, port, keepalive))

    def loop_start(self) -> None:
        self.loop_start_calls += 1

    def loop_stop(self) -> None:
        self.loop_stop_calls += 1

    def disconnect(self) -> None:
        self.disconnect_calls += 1

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))

    def publish(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.published.append((topic, payload, qos, retain))


def _make_service(monkeypatch: pytest.MonkeyPatch) -> tuple[MqttService, _FakeMqttClient]:
    monkeypatch.setenv("MQTT_TOPIC_PREFIX", "hydroshield/test-unit")
    monkeypatch.setenv("MQTT_DEVICE_ID", "esp32-test")
    settings = load_settings(load_env_file=False)
    fake_client = _FakeMqttClient()
    service = MqttService(settings, client=fake_client)  # type: ignore[arg-type]
    return service, fake_client


def test_start_is_idempotent_and_subscribes_on_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """start() hanya boleh memanggil connect_async & loop_start sekali."""
    service, client = _make_service(monkeypatch)
    service.start()
    service.start()

    assert len(client.connect_calls) == 1
    assert client.loop_start_calls == 1

    client.on_connect(client, None, None, _FakeReasonCode(0, is_failure=False), None)
    snapshot = service.get_snapshot()
    assert snapshot.broker_connected is True
    assert snapshot.broker_error is None
    assert client.subscriptions == [
        ("hydroshield/test-unit/esp32-test/telemetry", 0),
        ("hydroshield/test-unit/esp32-test/status", 1),
    ]

    service.stop()
    assert client.disconnect_calls == 1
    assert client.loop_stop_calls == 1
    assert service.get_snapshot().broker_connected is False


def test_start_handles_connection_exception_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Jika broker gagal diinisialisasi, aplikasi tidak boleh crash."""
    service, client = _make_service(monkeypatch)
    client.raise_on_connect = True

    service.start()
    snapshot = service.get_snapshot()
    assert snapshot.broker_connected is False
    assert snapshot.broker_error == "Broker tidak terjangkau"


def test_status_and_telemetry_messages_and_invalid_payload_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Payload valid memperbarui snapshot; payload rusak dicatat log dan dibuang."""
    service, client = _make_service(monkeypatch)
    settings = service.settings

    client.on_message(client, None, _FakeMessage(settings.status_topic, b"online"))
    assert service.get_snapshot().device_status == "online"

    client.on_message(client, None, _FakeMessage(settings.status_topic, b"status-ngawur"))
    assert service.get_snapshot().device_status == "online"

    valid_json = json.dumps(
        {
            "jarak_cm": 24.0,
            "suhu": 30.1,
            "lembap": 75,
            "batas_bahaya": 30,
            "batas_siaga": 45,
            "status": "BAHAYA",
            "pompa": True,
            "servo": 90,
            "buzzer": True,
            "kamera": True,
            "sensor_error": False,
            "uptime_ms": 5000,
        }
    ).encode("utf-8")
    client.on_message(client, None, _FakeMessage(settings.telemetry_topic, valid_json))

    snap1 = service.get_snapshot()
    assert snap1.latest_telemetry is not None
    assert snap1.latest_telemetry.status == "BAHAYA"
    assert snap1.total_messages_received == 1
    assert snap1.invalid_payload_count == 0

    with caplog.at_level(logging.WARNING):
        client.on_message(client, None, _FakeMessage(settings.telemetry_topic, b"{rusak"))

    snap2 = service.get_snapshot()
    assert snap2.invalid_payload_count == 1
    assert snap2.total_messages_received == 1
    assert snap2.latest_telemetry is not None
    assert snap2.latest_telemetry.status == "BAHAYA"
    assert "Payload telemetry tidak valid" in caplog.text

    client.on_message(client, None, _FakeMessage(settings.status_topic, b"offline"))
    assert service.get_snapshot().device_status == "offline"


def test_publish_command_and_ai_auto_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kontrol manual & AI auto-trigger mengirim payload cmd dengan QoS 1 non-retained."""
    monkeypatch.setenv("MQTT_TOPIC_PREFIX", "hydroshield/test-unit")
    monkeypatch.setenv("MQTT_DEVICE_ID", "esp32-test")
    settings = load_settings(load_env_file=False)
    fake_client = _FakeMqttClient()

    demo_df = generate_baseline_demo_dataset(rows_per_class=60, seed=11)
    bundle = train_and_evaluate(demo_df, min_rows=150)

    service = MqttService(
        settings,
        client=fake_client,  # type: ignore[arg-type]
        model_provider=lambda: bundle,
    )
    service.start()

    # Belum connected -> publish_command gagal dengan aman
    assert service.publish_command(ControlCommand(mode="auto")) is False

    fake_client.on_connect(fake_client, None, None, _FakeReasonCode(0, is_failure=False), None)
    assert service.publish_command(ControlCommand(batas_bahaya=35)) is True
    assert fake_client.published[-1] == (
        "hydroshield/test-unit/esp32-test/cmd",
        '{"batas_bahaya":35}',
        1,
        False,
    )

    # Aktifkan AI auto-control dan kirim telemetry BAHAYA
    service.set_ai_auto_control(True)
    bahaya_json = json.dumps(
        {
            "jarak_cm": 15.0,
            "suhu": 31.0,
            "lembap": 82.0,
            "batas_bahaya": 30,
            "batas_siaga": 45,
            "status": "BAHAYA",
            "pompa": False,
            "servo": 0,
            "buzzer": False,
            "kamera": False,
            "sensor_error": False,
            "uptime_ms": 9000,
        }
    ).encode("utf-8")
    fake_client.on_message(fake_client, None, _FakeMessage(settings.telemetry_topic, bahaya_json))

    assert service.get_snapshot().latest_prediction is not None
    assert service.get_snapshot().latest_prediction.predicted_label == "BAHAYA"
    last_topic, last_payload, last_qos, last_retain = fake_client.published[-1]
    assert last_topic == "hydroshield/test-unit/esp32-test/cmd"
    assert last_qos == 1
    assert last_retain is False
    assert json.loads(last_payload) == {
        "mode": "manual",
        "pompa": True,
        "servo": 90,
        "buzzer": True,
    }
