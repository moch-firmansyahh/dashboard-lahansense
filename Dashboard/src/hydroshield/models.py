"""Model data, validasi payload MQTT, perintah kontrol, dan kalkulasi level air."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

ALLOWED_STATUSES: frozenset[str] = frozenset({"AMAN", "SIAGA", "BAHAYA", "REC MANUAL"})
ALLOWED_CONTROL_MODES: frozenset[str] = frozenset({"auto", "manual"})
ALLOWED_SERVO_ANGLES: frozenset[int] = frozenset({0, 45, 90})
SENSOR_TIMEOUT_DISTANCE_CM: float = 999.0

REQUIRED_TELEMETRY_FIELDS: tuple[str, ...] = (
    "jarak_cm",
    "suhu",
    "lembap",
    "batas_bahaya",
    "batas_siaga",
    "status",
    "pompa",
    "servo",
    "buzzer",
    "kamera",
    "sensor_error",
    "uptime_ms",
)

DevicePresence = Literal["online", "offline", "unknown"]


class TelemetryValidationError(ValueError):
    """Error saat payload telemetry tidak sesuai kontrak MQTT."""


class CommandValidationError(ValueError):
    """Error saat payload perintah kontrol (cmd) tidak sesuai kontrak MQTT."""


@dataclass(frozen=True)
class TelemetryPayload:
    """Representasi payload telemetry tervalidasi dari ESP32."""

    jarak_cm: float
    suhu: float | None
    lembap: float | None
    batas_bahaya: int
    batas_siaga: int
    status: str
    pompa: bool
    servo: int
    buzzer: bool
    kamera: bool
    sensor_error: bool
    uptime_ms: int

    @property
    def is_sensor_error(self) -> bool:
        """True jika sensor timeout (jarak >= 999) atau flag sensor_error aktif."""
        return self.sensor_error or self.jarak_cm >= SENSOR_TIMEOUT_DISTANCE_CM


@dataclass(frozen=True)
class ControlCommand:
    """Perintah kontrol ke ESP32 sesuai bagian 4 MQTT_CONTRACT.md."""

    mode: str | None = None
    pompa: bool | None = None
    servo: int | None = None
    buzzer: bool | None = None
    batas_bahaya: int | None = None

    def to_payload_dict(self) -> dict[str, Any]:
        """Konversi dan validasi perintah kontrol menjadi dict JSON."""
        payload: dict[str, Any] = {}

        if self.mode is not None:
            if self.mode not in ALLOWED_CONTROL_MODES:
                raise CommandValidationError(
                    f"Mode kontrol harus 'auto' atau 'manual', dapat: {self.mode!r}"
                )
            payload["mode"] = self.mode

        if self.pompa is not None:
            if not isinstance(self.pompa, bool):
                raise CommandValidationError("Field 'pompa' harus boolean")
            payload["pompa"] = self.pompa

        if self.servo is not None:
            if isinstance(self.servo, bool) or self.servo not in ALLOWED_SERVO_ANGLES:
                raise CommandValidationError(
                    f"Sudut servo harus 0, 45, atau 90, dapat: {self.servo!r}"
                )
            payload["servo"] = self.servo

        if self.buzzer is not None:
            if not isinstance(self.buzzer, bool):
                raise CommandValidationError("Field 'buzzer' harus boolean")
            payload["buzzer"] = self.buzzer

        if self.batas_bahaya is not None:
            if isinstance(self.batas_bahaya, bool) or not isinstance(self.batas_bahaya, int):
                raise CommandValidationError("Field 'batas_bahaya' harus integer")
            if not 10 <= self.batas_bahaya <= 100:
                raise CommandValidationError(
                    f"Field 'batas_bahaya' harus di rentang 10..100, dapat: {self.batas_bahaya}"
                )
            payload["batas_bahaya"] = self.batas_bahaya

        if not payload:
            raise CommandValidationError("Minimal satu field perintah kontrol harus diisi")
        return payload

    def to_json(self) -> str:
        """Serialisasi perintah kontrol ke JSON satu baris."""
        return json.dumps(self.to_payload_dict(), separators=(",", ":"))


@dataclass(frozen=True)
class PredictionResult:
    """Hasil prediksi status air oleh model Machine Learning."""

    predicted_label: str
    confidence: float
    probabilities: dict[str, float]
    model_name: str
    source_dataset: str


@dataclass(frozen=True)
class MqttSnapshot:
    """Snapshot immutable state MQTT terkini untuk dibaca oleh UI Streamlit."""

    broker_connected: bool
    broker_error: str | None
    device_status: DevicePresence
    device_status_updated_at: datetime | None
    latest_telemetry: TelemetryPayload | None
    last_telemetry_at: datetime | None
    last_telemetry_monotonic: float | None
    invalid_payload_count: int
    total_messages_received: int
    latest_prediction: PredictionResult | None = None

    def seconds_since_telemetry(self, now_monotonic: float) -> float | None:
        """Selisih waktu dalam detik sejak telemetry terakhir diterima."""
        if self.last_telemetry_monotonic is None:
            return None
        return max(0.0, now_monotonic - self.last_telemetry_monotonic)

    def is_data_stale(self, now_monotonic: float, stale_timeout_s: float) -> bool:
        """True jika pernah menerima telemetry dan melewati batas STALE_TIMEOUT_S."""
        elapsed = self.seconds_since_telemetry(now_monotonic)
        if elapsed is None:
            return False
        return elapsed > stale_timeout_s


def _require_float(data: dict[str, Any], key: str, *, allow_none: bool = False) -> float | None:
    value = data[key]
    if value is None:
        if allow_none:
            return None
        raise TelemetryValidationError(f"Field '{key}' tidak boleh null")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TelemetryValidationError(f"Field '{key}' harus angka, dapat: {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise TelemetryValidationError(f"Field '{key}' tidak boleh NaN atau Inf")
    return result


def _require_int(data: dict[str, Any], key: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TelemetryValidationError(
            f"Field '{key}' harus integer, dapat: {type(value).__name__}"
        )
    return value


def _require_bool(data: dict[str, Any], key: str) -> bool:
    value = data[key]
    if not isinstance(value, bool):
        raise TelemetryValidationError(
            f"Field '{key}' harus boolean, dapat: {type(value).__name__}"
        )
    return value


def parse_telemetry_payload(raw_payload: str | bytes) -> TelemetryPayload:
    """Parse dan validasi JSON telemetry sesuai MQTT_CONTRACT.md."""
    try:
        text = raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else raw_payload
    except UnicodeDecodeError as exc:
        raise TelemetryValidationError("Payload bukan UTF-8 yang valid") from exc

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TelemetryValidationError(f"Payload bukan JSON valid: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise TelemetryValidationError("Payload JSON harus berupa objek")

    missing = [field for field in REQUIRED_TELEMETRY_FIELDS if field not in data]
    if missing:
        raise TelemetryValidationError(f"Field wajib tidak ada: {', '.join(missing)}")

    jarak_cm = _require_float(data, "jarak_cm")
    assert jarak_cm is not None
    if jarak_cm < 0:
        raise TelemetryValidationError(f"Field 'jarak_cm' tidak boleh negatif: {jarak_cm}")

    suhu = _require_float(data, "suhu", allow_none=True)
    lembap = _require_float(data, "lembap", allow_none=True)
    if lembap is not None and not (0.0 <= lembap <= 100.0):
        raise TelemetryValidationError(f"Field 'lembap' di luar rentang 0..100: {lembap}")

    batas_bahaya = _require_int(data, "batas_bahaya")
    batas_siaga = _require_int(data, "batas_siaga")
    if batas_bahaya <= 0 or batas_siaga <= 0:
        raise TelemetryValidationError("Nilai 'batas_bahaya' dan 'batas_siaga' harus > 0")

    status = data["status"]
    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        raise TelemetryValidationError(f"Status tidak valid: {status!r}")

    pompa = _require_bool(data, "pompa")
    servo = _require_int(data, "servo")
    if servo not in ALLOWED_SERVO_ANGLES:
        raise TelemetryValidationError(f"Sudut servo harus 0, 45, atau 90, dapat: {servo}")

    buzzer = _require_bool(data, "buzzer")
    kamera = _require_bool(data, "kamera")
    sensor_error = _require_bool(data, "sensor_error")

    uptime_ms = _require_int(data, "uptime_ms")
    if uptime_ms < 0:
        raise TelemetryValidationError(f"Field 'uptime_ms' tidak boleh negatif: {uptime_ms}")

    return TelemetryPayload(
        jarak_cm=jarak_cm,
        suhu=suhu,
        lembap=lembap,
        batas_bahaya=batas_bahaya,
        batas_siaga=batas_siaga,
        status=status,
        pompa=pompa,
        servo=servo,
        buzzer=buzzer,
        kamera=kamera,
        sensor_error=sensor_error,
        uptime_ms=uptime_ms,
    )


def calculate_water_level_percent(
    telemetry: TelemetryPayload,
    tinggi_tandon_cm: float,
) -> float | None:
    """Hitung persentase level air sesuai MQTT_CONTRACT.md, atau None jika sensor error."""
    if telemetry.is_sensor_error or tinggi_tandon_cm <= 0:
        return None
    raw_percent = (tinggi_tandon_cm - telemetry.jarak_cm) / tinggi_tandon_cm * 100.0
    return max(0.0, min(100.0, raw_percent))


def actuator_targets_for_status(status: str) -> ControlCommand:
    """Tentukan aksi aktuator aman untuk suatu kelas prediksi ML sesuai logika alat."""
    if status == "BAHAYA":
        return ControlCommand(mode="manual", pompa=True, servo=90, buzzer=True)
    if status == "SIAGA":
        return ControlCommand(mode="manual", pompa=False, servo=45, buzzer=False)
    return ControlCommand(mode="manual", pompa=False, servo=0, buzzer=False)
