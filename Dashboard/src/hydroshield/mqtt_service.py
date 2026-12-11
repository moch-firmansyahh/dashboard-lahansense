"""Layanan MQTT thread-safe untuk telemetry, status perangkat, dan perintah kontrol."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import paho.mqtt.client as mqtt

from hydroshield.config import Settings
from hydroshield.ml.pipeline import LoadedModelBundle, predict_telemetry
from hydroshield.models import (
    ControlCommand,
    DevicePresence,
    MqttSnapshot,
    PredictionResult,
    TelemetryPayload,
    TelemetryValidationError,
    actuator_targets_for_status,
    parse_telemetry_payload,
)

if TYPE_CHECKING:
    from hydroshield.storage import HistoryStorage

logger = logging.getLogger(__name__)


class MqttService:
    """Mengelola koneksi MQTT persisten dan state terbaru perangkat secara thread-safe."""

    def __init__(
        self,
        settings: Settings,
        client: mqtt.Client | None = None,
        storage: HistoryStorage | None = None,
        model_provider: Callable[[], LoadedModelBundle | None] | None = None,
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._model_provider = model_provider
        self._lock = threading.Lock()
        self._started = False

        self._broker_connected = False
        self._broker_error: str | None = None
        self._device_status: DevicePresence = "unknown"
        self._device_status_updated_at: datetime | None = None
        self._latest_telemetry: TelemetryPayload | None = None
        self._latest_prediction: PredictionResult | None = None
        self._last_telemetry_at: datetime | None = None
        self._last_telemetry_monotonic: float | None = None
        self._invalid_payload_count = 0
        self._total_messages_received = 0
        self._ai_auto_control = False
        self._last_ai_triggered_label: str | None = None

        client_id = f"{settings.mqtt_client_id_prefix}-{uuid.uuid4().hex[:8]}"
        self._client = client or mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            clean_session=True,
        )
        if settings.mqtt_username:
            self._client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    @property
    def settings(self) -> Settings:
        """Konfigurasi yang digunakan layanan MQTT ini."""
        return self._settings

    def start(self) -> None:
        """Mulai koneksi MQTT non-blocking beserta background network loop (idempoten)."""
        with self._lock:
            if self._started:
                return
            self._started = True

        try:
            self._client.connect_async(
                self._settings.mqtt_broker_host,
                self._settings.mqtt_broker_port,
                keepalive=60,
            )
            self._client.loop_start()
            logger.info(
                "Memulai koneksi MQTT ke %s:%s (topic dasar: %s)",
                self._settings.mqtt_broker_host,
                self._settings.mqtt_broker_port,
                self._settings.base_topic,
            )
        except Exception as exc:
            with self._lock:
                self._broker_connected = False
                self._broker_error = str(exc)
            logger.exception("Gagal menginisialisasi koneksi MQTT: %s", exc)

    def stop(self) -> None:
        """Hentikan loop jaringan MQTT dan putus koneksi dengan rapi."""
        with self._lock:
            if not self._started:
                return
            self._started = False

        try:
            self._client.disconnect()
        except Exception:
            logger.debug("Error saat disconnect MQTT diabaikan", exc_info=True)
        try:
            self._client.loop_stop()
        except Exception:
            logger.debug("Error saat loop_stop MQTT diabaikan", exc_info=True)

        with self._lock:
            self._broker_connected = False

    def set_ai_auto_control(self, enabled: bool) -> None:
        """Aktifkan atau nonaktifkan trigger aktuator otomatis dari prediksi model ML."""
        with self._lock:
            self._ai_auto_control = enabled
            if not enabled:
                self._last_ai_triggered_label = None

    def is_ai_auto_control_enabled(self) -> bool:
        """Periksa apakah kontrol otomatis berbasis prediksi ML sedang aktif."""
        with self._lock:
            return self._ai_auto_control

    def publish_command(self, command: ControlCommand, *, source: str = "MANUAL") -> bool:
        """Kirim perintah JSON kontrol ke topic cmd (QoS 1, tidak retained)."""
        payload_json = command.to_json()

        with self._lock:
            connected = self._broker_connected

        if not connected:
            logger.warning("Gagal kirim cmd (%s): broker belum terhubung", payload_json)
            return False

        try:
            self._client.publish(
                self._settings.cmd_topic,
                payload=payload_json,
                qos=1,
                retain=False,
            )
            logger.info(
                "Perintah kontrol terkirim ke %s: %s", self._settings.cmd_topic, payload_json
            )
            if self._storage is not None:
                self._storage.record_event(
                    event_type=f"CONTROL_{source}",
                    new_status="CMD_SENT",
                    detail=f"Kirim perintah ({source}): {payload_json}",
                )
            return True
        except Exception as exc:
            logger.exception("Error saat publish cmd MQTT: %s", exc)
            return False

    def get_snapshot(self) -> MqttSnapshot:
        """Ambil salinan state terkini secara thread-safe."""
        with self._lock:
            return MqttSnapshot(
                broker_connected=self._broker_connected,
                broker_error=self._broker_error,
                device_status=self._device_status,
                device_status_updated_at=self._device_status_updated_at,
                latest_telemetry=self._latest_telemetry,
                last_telemetry_at=self._last_telemetry_at,
                last_telemetry_monotonic=self._last_telemetry_monotonic,
                invalid_payload_count=self._invalid_payload_count,
                total_messages_received=self._total_messages_received,
                latest_prediction=self._latest_prediction,
            )

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        is_failure = getattr(reason_code, "is_failure", reason_code != 0)
        if is_failure:
            with self._lock:
                self._broker_connected = False
                self._broker_error = f"Koneksi ditolak broker: {reason_code}"
            logger.warning("Koneksi MQTT gagal: %s", reason_code)
            return

        with self._lock:
            self._broker_connected = True
            self._broker_error = None

        client.subscribe(self._settings.telemetry_topic, qos=0)
        client.subscribe(self._settings.status_topic, qos=1)
        logger.info(
            "Terhubung ke broker MQTT, subscribe ke %s dan %s",
            self._settings.telemetry_topic,
            self._settings.status_topic,
        )

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        with self._lock:
            self._broker_connected = False
            if getattr(reason_code, "is_failure", False):
                self._broker_error = f"Terputus dari broker: {reason_code}"
        logger.info("Terputus dari broker MQTT (reason=%s)", reason_code)

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage,
    ) -> None:
        topic = msg.topic
        if topic == self._settings.status_topic:
            self._handle_status_message(msg.payload)
        elif topic == self._settings.telemetry_topic:
            self._handle_telemetry_message(msg.payload)
        else:
            logger.debug("Pesan pada topic tidak dikenal diabaikan: %s", topic)

    def _handle_status_message(self, raw_payload: bytes) -> None:
        try:
            text = raw_payload.decode("utf-8").strip().lower()
        except UnicodeDecodeError:
            logger.warning("Payload status perangkat bukan UTF-8 yang valid")
            return

        if text not in ("online", "offline"):
            logger.warning("Payload status perangkat tidak valid: %r", text[:50])
            return

        presence: DevicePresence = "online" if text == "online" else "offline"
        with self._lock:
            previous = self._device_status
            self._device_status = presence
            self._device_status_updated_at = datetime.now().astimezone()
        if self._storage is not None and previous != presence:
            try:
                self._storage.record_event(
                    event_type="DEVICE_PRESENCE",
                    previous_status=previous.upper(),
                    new_status=presence.upper(),
                    detail=f"Status perangkat berubah menjadi {presence}",
                )
            except Exception:
                logger.exception("Gagal mencatat event status perangkat")
        logger.info("Status perangkat diperbarui: %s", presence)

    def _handle_telemetry_message(self, raw_payload: bytes) -> None:
        try:
            telemetry = parse_telemetry_payload(raw_payload)
        except TelemetryValidationError as exc:
            with self._lock:
                self._invalid_payload_count += 1
            preview = raw_payload[:160].decode("utf-8", errors="replace")
            logger.warning("Payload telemetry tidak valid (%s): %s", exc, preview)
            return

        prediction: PredictionResult | None = None
        if self._model_provider is not None:
            try:
                prediction = predict_telemetry(self._model_provider(), telemetry)
            except Exception:
                logger.exception("Gagal menjalankan prediksi ML live")

        now_wall = datetime.now().astimezone()
        now_mono = time.monotonic()
        with self._lock:
            self._latest_telemetry = telemetry
            self._latest_prediction = prediction
            self._last_telemetry_at = now_wall
            self._last_telemetry_monotonic = now_mono
            self._total_messages_received += 1

        if self._storage is not None:
            try:
                self._storage.record_telemetry(
                    telemetry,
                    tinggi_tandon_cm=self._settings.tinggi_tandon_cm,
                    prediction=prediction,
                    recorded_at=now_wall,
                )
            except Exception:
                logger.exception("Gagal menyimpan telemetry ke SQLite")

        if prediction is not None and not telemetry.is_sensor_error:
            should_trigger = False
            with self._lock:
                if (
                    self._ai_auto_control
                    and self._broker_connected
                    and prediction.predicted_label != self._last_ai_triggered_label
                ):
                    self._last_ai_triggered_label = prediction.predicted_label
                    should_trigger = True

            if should_trigger:
                cmd = actuator_targets_for_status(prediction.predicted_label)
                self.publish_command(cmd, source="AI_PREDICTION")
