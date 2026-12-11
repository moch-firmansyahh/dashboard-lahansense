"""Simulator ESP32 HYDROSHIELD yang mengikuti kontrak MQTT_CONTRACT.md dan PRD.md."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from hydroshield.config import Settings, configure_logging, load_settings  # noqa: E402

logger = logging.getLogger("hydroshield.simulator")


@dataclass(frozen=True)
class SimStep:
    """Satu frame kondisi sensor yang dipublish simulator."""

    jarak_cm: float
    suhu: float | None
    lembap: float | None
    batas_bahaya: int
    rec_manual: bool = False
    sensor_error: bool = False


@dataclass
class SimulatorControlState:
    """State kontrol jarak jauh yang diterima simulator dari topic cmd."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    mode: str = "auto"
    manual_pompa: bool = False
    manual_servo: int = 0
    manual_buzzer: bool = False
    batas_bahaya_override: int | None = None

    def apply_cmd(self, raw_payload: bytes) -> None:
        """Terapkan payload JSON perintah kontrol dari dashboard sesuai MQTT_CONTRACT.md."""
        try:
            data = json.loads(raw_payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Simulator mengabaikan cmd rusak: %r", raw_payload[:100])
            return

        if not isinstance(data, dict) or not data:
            return

        with self.lock:
            mode = data.get("mode")
            if mode in ("auto", "manual"):
                self.mode = mode
                if mode == "auto":
                    self.batas_bahaya_override = None

            if "batas_bahaya" in data and isinstance(data["batas_bahaya"], int):
                val = data["batas_bahaya"]
                if not isinstance(val, bool) and 10 <= val <= 100:
                    self.batas_bahaya_override = val

            if self.mode == "manual":
                if "pompa" in data and isinstance(data["pompa"], bool):
                    self.manual_pompa = data["pompa"]
                if (
                    "servo" in data
                    and isinstance(data["servo"], int)
                    and not isinstance(data["servo"], bool)
                    and data["servo"] in (0, 45, 90)
                ):
                    self.manual_servo = data["servo"]
                if "buzzer" in data and isinstance(data["buzzer"], bool):
                    self.manual_buzzer = data["buzzer"]

            logger.info(
                "Simulator menerima cmd -> mode=%s, pompa=%s, servo=%s, buzzer=%s, batas=%s",
                self.mode,
                self.manual_pompa,
                self.manual_servo,
                self.manual_buzzer,
                self.batas_bahaya_override,
            )


def build_telemetry_dict(
    step: SimStep,
    uptime_ms: int,
    control: SimulatorControlState | None = None,
) -> dict[str, Any]:
    """Bangun payload JSON telemetry sesuai logika firmware di PRD.md dan MQTT_CONTRACT.md."""
    batas_bahaya = step.batas_bahaya
    mode = "auto"
    manual_pompa = False
    manual_servo = 0
    manual_buzzer = False

    if control is not None:
        with control.lock:
            mode = control.mode
            if control.batas_bahaya_override is not None:
                batas_bahaya = control.batas_bahaya_override
            manual_pompa = control.manual_pompa
            manual_servo = control.manual_servo
            manual_buzzer = control.manual_buzzer

    batas_siaga = batas_bahaya + 15
    is_error = step.sensor_error or step.jarak_cm >= 999.0

    if step.rec_manual:
        status = "REC MANUAL"
        pompa = False
        servo = 0
        buzzer = False
        kamera = True
    elif step.jarak_cm <= batas_bahaya:
        status = "BAHAYA"
        pompa = True
        servo = 90
        buzzer = True
        kamera = True
    elif step.jarak_cm <= batas_siaga:
        status = "SIAGA"
        pompa = False
        servo = 45
        buzzer = False
        kamera = False
    else:
        status = "AMAN"
        pompa = False
        servo = 0
        buzzer = False
        kamera = False

    if mode == "manual":
        pompa = manual_pompa
        servo = manual_servo
        buzzer = manual_buzzer

    return {
        "jarak_cm": round(step.jarak_cm, 1),
        "suhu": round(step.suhu, 1) if step.suhu is not None else None,
        "lembap": round(step.lembap, 1) if step.lembap is not None else None,
        "batas_bahaya": batas_bahaya,
        "batas_siaga": batas_siaga,
        "status": status,
        "pompa": pompa,
        "servo": servo,
        "buzzer": buzzer,
        "kamera": kamera,
        "sensor_error": is_error,
        "uptime_ms": uptime_ms,
    }


def get_scenario_steps(name: str, batas_bahaya: int) -> list[SimStep]:
    """Kembalikan daftar langkah simulasi berdasarkan nama skenario."""
    if name == "aman":
        return [SimStep(jarak_cm=82.0, suhu=28.5, lembap=68.0, batas_bahaya=batas_bahaya)]
    if name == "siaga":
        return [
            SimStep(
                jarak_cm=float(batas_bahaya + 8),
                suhu=29.4,
                lembap=71.0,
                batas_bahaya=batas_bahaya,
            )
        ]
    if name == "bahaya":
        return [
            SimStep(
                jarak_cm=max(5.0, float(batas_bahaya - 8)),
                suhu=30.2,
                lembap=79.0,
                batas_bahaya=batas_bahaya,
            )
        ]
    if name == "rec_manual":
        return [
            SimStep(
                jarak_cm=75.0,
                suhu=28.8,
                lembap=70.0,
                batas_bahaya=batas_bahaya,
                rec_manual=True,
            )
        ]
    if name == "sensor_error":
        return [
            SimStep(
                jarak_cm=999.0,
                suhu=None,
                lembap=None,
                batas_bahaya=batas_bahaya,
                sensor_error=True,
            )
        ]
    return [
        SimStep(jarak_cm=90.0, suhu=28.1, lembap=66.0, batas_bahaya=batas_bahaya),
        SimStep(jarak_cm=72.0, suhu=28.4, lembap=67.0, batas_bahaya=batas_bahaya),
        SimStep(
            jarak_cm=float(batas_bahaya + 12),
            suhu=29.0,
            lembap=70.0,
            batas_bahaya=batas_bahaya,
        ),
        SimStep(
            jarak_cm=float(batas_bahaya + 5),
            suhu=29.5,
            lembap=73.0,
            batas_bahaya=batas_bahaya,
        ),
        SimStep(
            jarak_cm=max(5.0, float(batas_bahaya - 5)),
            suhu=30.1,
            lembap=77.0,
            batas_bahaya=batas_bahaya,
        ),
        SimStep(
            jarak_cm=max(5.0, float(batas_bahaya - 10)),
            suhu=30.4,
            lembap=80.0,
            batas_bahaya=batas_bahaya,
        ),
        SimStep(
            jarak_cm=78.0,
            suhu=29.2,
            lembap=72.0,
            batas_bahaya=batas_bahaya,
            rec_manual=True,
        ),
        SimStep(
            jarak_cm=999.0,
            suhu=None,
            lembap=None,
            batas_bahaya=batas_bahaya,
            sensor_error=True,
        ),
    ]


def create_simulator_client(
    settings: Settings,
    control: SimulatorControlState | None = None,
) -> mqtt.Client:
    """Buat klien MQTT untuk simulator dengan LWT 'offline' dan subscriber cmd."""
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"hydroshield-sim-{settings.mqtt_device_id}",
        clean_session=True,
    )
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    client.will_set(settings.status_topic, payload="offline", qos=1, retain=True)

    def on_connect(
        c: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        is_failure = getattr(reason_code, "is_failure", reason_code != 0)
        if not is_failure:
            c.publish(settings.status_topic, payload="online", qos=1, retain=True)
            c.subscribe(settings.cmd_topic, qos=1)
            logger.info(
                "Simulator terhubung, status 'online' dikirim & subscribe ke %s",
                settings.cmd_topic,
            )
        else:
            logger.error("Simulator gagal terhubung ke broker: %s", reason_code)

    def on_message(
        c: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage,
    ) -> None:
        if control is not None and msg.topic == settings.cmd_topic:
            control.apply_cmd(msg.payload)

    client.on_connect = on_connect
    client.on_message = on_message
    return client


def run_simulator(
    *,
    scenario: str = "cycle",
    batas_bahaya: int = 30,
    interval_s: float = 1.0,
    hold_steps: int = 4,
    once: bool = False,
) -> None:
    """Jalankan loop publish simulator ke broker MQTT sesuai .env."""
    settings = load_settings()
    configure_logging(settings.log_level)

    if not 10 <= batas_bahaya <= 100:
        raise ValueError("batas_bahaya harus berada di rentang 10 sampai 100 cm")

    steps = get_scenario_steps(scenario, batas_bahaya)
    control = SimulatorControlState()
    client = create_simulator_client(settings, control=control)
    running = True

    def handle_stop(signum: int, frame: Any) -> None:
        nonlocal running
        logger.info("Menerima sinyal berhenti (%s), menutup simulator...", signum)
        running = False

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    logger.info(
        "Menghubungkan simulator ke %s:%s (topic: %s)",
        settings.mqtt_broker_host,
        settings.mqtt_broker_port,
        settings.telemetry_topic,
    )
    client.connect(settings.mqtt_broker_host, settings.mqtt_broker_port, keepalive=60)
    client.loop_start()

    start_mono = time.monotonic()
    tick = 0
    try:
        while running:
            step_idx = (tick // max(1, hold_steps)) % len(steps)
            uptime_ms = int((time.monotonic() - start_mono) * 1000)
            payload = build_telemetry_dict(steps[step_idx], uptime_ms=uptime_ms, control=control)
            client.publish(
                settings.telemetry_topic,
                payload=json.dumps(payload),
                qos=0,
                retain=False,
            )
            logger.info("Publish telemetry #%d: %s", tick + 1, payload)
            tick += 1
            if once:
                break
            time.sleep(interval_s)
    finally:
        try:
            info = client.publish(settings.status_topic, payload="offline", qos=1, retain=True)
            info.wait_for_publish(timeout=2.0)
        except Exception:
            logger.debug("Gagal mengirim status offline saat shutdown", exc_info=True)
        client.disconnect()
        client.loop_stop()
        logger.info("Simulator berhenti dengan rapi.")


def main() -> None:
    """CLI entrypoint untuk simulator ESP32 HYDROSHIELD."""
    parser = argparse.ArgumentParser(description="Simulator ESP32 HYDROSHIELD via MQTT")
    parser.add_argument(
        "--scenario",
        choices=["cycle", "aman", "siaga", "bahaya", "rec_manual", "sensor_error"],
        default="cycle",
        help="Skenario data sensor yang dipublish (default: cycle)",
    )
    parser.add_argument(
        "--batas-bahaya",
        type=int,
        default=30,
        help="Nilai batas_bahaya dalam cm (10..100, default: 30)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Interval publish telemetry dalam detik (default: 1.0)",
    )
    parser.add_argument(
        "--hold-steps",
        type=int,
        default=4,
        help="Jumlah detik bertahan per fase pada skenario cycle (default: 4)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Kirim satu pesan telemetry lalu berhenti",
    )
    args = parser.parse_args()
    run_simulator(
        scenario=args.scenario,
        batas_bahaya=args.batas_bahaya,
        interval_s=args.interval,
        hold_steps=args.hold_steps,
        once=args.once,
    )


if __name__ == "__main__":
    main()
