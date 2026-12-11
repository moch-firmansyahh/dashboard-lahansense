"""Konfigurasi aplikasi HYDROSHIELD yang dimuat dari environment / file .env."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Konfigurasi runtime untuk koneksi MQTT, penyimpanan, ML, dan LLM opsional."""

    mqtt_broker_host: str
    mqtt_broker_port: int
    mqtt_username: str | None
    mqtt_password: str | None
    mqtt_topic_prefix: str
    mqtt_device_id: str
    mqtt_client_id_prefix: str
    tinggi_tandon_cm: float
    stale_timeout_s: float
    db_path: str
    dataset_path: str
    model_path: str
    llm_provider: str
    gemini_api_key: str | None
    gemini_model: str
    ollama_base_url: str
    ollama_model: str
    log_level: str

    @property
    def base_topic(self) -> str:
        """Prefix topic lengkap untuk perangkat target."""
        return f"{self.mqtt_topic_prefix}/{self.mqtt_device_id}"

    @property
    def telemetry_topic(self) -> str:
        """Topic MQTT untuk menerima data telemetry dari ESP32."""
        return f"{self.base_topic}/telemetry"

    @property
    def status_topic(self) -> str:
        """Topic MQTT untuk menerima status online/offline (LWT) ESP32."""
        return f"{self.base_topic}/status"

    @property
    def cmd_topic(self) -> str:
        """Topic MQTT untuk mengirim perintah kontrol ke ESP32."""
        return f"{self.base_topic}/cmd"


def _parse_positive_float(name: str, raw_value: str) -> float:
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"Konfigurasi {name} harus berupa angka, dapat: {raw_value!r}") from exc
    if value <= 0:
        raise ValueError(f"Konfigurasi {name} harus lebih dari 0, dapat: {value}")
    return value


def _parse_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"Konfigurasi MQTT_BROKER_PORT harus integer, dapat: {raw_value!r}"
        ) from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"Konfigurasi MQTT_BROKER_PORT harus di rentang 1..65535, dapat: {port}")
    return port


def _clean_topic_segment(name: str, raw_value: str) -> str:
    cleaned = raw_value.strip().strip("/")
    if not cleaned:
        raise ValueError(f"Konfigurasi {name} tidak boleh kosong")
    return cleaned


def load_settings(*, load_env_file: bool = True) -> Settings:
    """Muat konfigurasi dari environment variables (dan opsional .env)."""
    if load_env_file:
        load_dotenv()

    host = os.getenv("MQTT_BROKER_HOST", "broker.hivemq.com").strip()
    if not host:
        raise ValueError("Konfigurasi MQTT_BROKER_HOST tidak boleh kosong")

    port = _parse_port(os.getenv("MQTT_BROKER_PORT", "1883").strip())
    username = os.getenv("MQTT_USERNAME", "").strip() or None
    password = os.getenv("MQTT_PASSWORD", "").strip() or None
    topic_prefix = _clean_topic_segment(
        "MQTT_TOPIC_PREFIX",
        os.getenv("MQTT_TOPIC_PREFIX", "hydroshield/firman"),
    )
    device_id = _clean_topic_segment(
        "MQTT_DEVICE_ID",
        os.getenv("MQTT_DEVICE_ID", "esp32-01"),
    )
    client_id_prefix = (
        os.getenv("MQTT_CLIENT_ID_PREFIX", "hydroshield-dashboard").strip()
        or "hydroshield-dashboard"
    )
    tinggi_tandon_cm = _parse_positive_float(
        "TINGGI_TANDON_CM",
        os.getenv("TINGGI_TANDON_CM", "120.0").strip(),
    )
    stale_timeout_s = _parse_positive_float(
        "STALE_TIMEOUT_S",
        os.getenv("STALE_TIMEOUT_S", "5.0").strip(),
    )
    db_path = os.getenv("HYDROSHIELD_DB_PATH", "data/hydroshield.db").strip() or (
        "data/hydroshield.db"
    )
    dataset_path = os.getenv("HYDROSHIELD_DATASET_PATH", "data/sensor_dataset.csv").strip() or (
        "data/sensor_dataset.csv"
    )
    model_path = os.getenv("HYDROSHIELD_MODEL_PATH", "models/hydroshield_model.joblib").strip() or (
        "models/hydroshield_model.joblib"
    )
    llm_provider = os.getenv("LLM_PROVIDER", "none").strip().lower() or "none"
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip() or None
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    ollama_base_url = (
        os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/")
        or "http://localhost:11434"
    )
    ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"

    return Settings(
        mqtt_broker_host=host,
        mqtt_broker_port=port,
        mqtt_username=username,
        mqtt_password=password,
        mqtt_topic_prefix=topic_prefix,
        mqtt_device_id=device_id,
        mqtt_client_id_prefix=client_id_prefix,
        tinggi_tandon_cm=tinggi_tandon_cm,
        stale_timeout_s=stale_timeout_s,
        db_path=db_path,
        dataset_path=dataset_path,
        model_path=model_path,
        llm_provider=llm_provider,
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        log_level=log_level,
    )


def configure_logging(level_name: str = "INFO") -> None:
    """Konfigurasi format logging standar aplikasi."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
