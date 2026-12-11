"""Entrypoint aplikasi Streamlit untuk HYDROSHIELD Dashboard (Stage 3 Lengkap)."""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from hydroshield.config import Settings, configure_logging, load_settings  # noqa: E402
from hydroshield.ml.pipeline import (  # noqa: E402
    ModelRegistry,
    generate_baseline_demo_dataset,
    predict_telemetry,
    train_and_evaluate,
)
from hydroshield.models import (  # noqa: E402
    ControlCommand,
    MqttSnapshot,
    TelemetryPayload,
    actuator_targets_for_status,
)
from hydroshield.mqtt_service import MqttService  # noqa: E402
from hydroshield.storage import HistoryStorage  # noqa: E402
from hydroshield.ui.assistant_panel import render_assistant_tab  # noqa: E402
from hydroshield.ui.charts import render_history_tab  # noqa: E402
from hydroshield.ui.components import (  # noqa: E402
    inject_theme,
    render_actuators,
    render_alerts,
    render_connection_bar,
    render_control_panel,
    render_header,
    render_ml_prediction_card,
    render_sensor_metrics,
    render_water_status_banner,
)
from hydroshield.ui.ml_panel import render_ml_tab  # noqa: E402

st.set_page_config(
    page_title="HYDROSHIELD Dashboard",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="collapsed",
)


@st.cache_resource
def get_app_settings() -> Settings:
    """Muat konfigurasi aplikasi sekali dan cache di resource Streamlit."""
    settings = load_settings()
    configure_logging(settings.log_level)
    return settings


@st.cache_resource
def get_history_storage(_settings: Settings) -> HistoryStorage:
    """Buat satu instance SQLite HistoryStorage lintas rerun."""
    return HistoryStorage(_settings.db_path)


@st.cache_resource
def get_model_registry(_settings: Settings) -> ModelRegistry:
    """Muat model ML atau buat baseline demo awal bila belum ada model tersimpan."""
    registry = ModelRegistry(_settings.model_path)
    if registry.get_bundle() is None:
        demo_df = generate_baseline_demo_dataset()
        bundle = train_and_evaluate(
            demo_df,
            algorithm="random_forest",
            source_dataset="Baseline Simulasi Awal",
            is_simulated_baseline=True,
            min_rows=150,
        )
        registry.set_bundle(bundle)
    return registry


@st.cache_resource
def get_mqtt_service(
    _settings: Settings,
    _storage: HistoryStorage,
    _registry: ModelRegistry,
) -> MqttService:
    """Buat dan jalankan satu instance MqttService persisten lintas rerun."""
    service = MqttService(
        _settings,
        storage=_storage,
        model_provider=_registry.get_bundle,
    )
    service.start()
    return service


def _build_simulated_telemetry(
    *,
    preset: str,
    manual_jarak: float,
    tick: int,
    batas_override: int | None,
    mode: str,
    manual_pompa: bool,
    manual_servo: int,
    manual_buzzer: bool,
) -> TelemetryPayload:
    batas_bahaya = batas_override if batas_override is not None else 30
    batas_siaga = batas_bahaya + 15

    if preset == "Otomatis (Naik-Turun)":
        cycle_distances = [88.0, 68.0, 42.0, 34.0, 22.0, 16.0, 38.0, 76.0]
        jarak = cycle_distances[(tick // 3) % len(cycle_distances)]
        suhu: float | None = 28.0 + ((tick % 5) * 0.4)
        lembap: float | None = 68.0 + (tick % 8)
    elif preset == "AMAN":
        jarak, suhu, lembap = 82.0, 28.2, 66.0
    elif preset == "SIAGA":
        jarak, suhu, lembap = float(batas_bahaya + 7), 29.4, 73.0
    elif preset == "BAHAYA":
        jarak, suhu, lembap = max(6.0, float(batas_bahaya - 8)), 30.6, 82.0
    elif preset == "Sensor Error (999)":
        jarak, suhu, lembap = 999.0, None, None
    else:
        jarak, suhu, lembap = float(manual_jarak), 29.1, 71.0

    is_error = jarak >= 999.0
    if jarak <= batas_bahaya:
        status, pompa, servo, buzzer, kamera = "BAHAYA", True, 90, True, True
    elif jarak <= batas_siaga:
        status, pompa, servo, buzzer, kamera = "SIAGA", False, 45, False, False
    else:
        status, pompa, servo, buzzer, kamera = "AMAN", False, 0, False, False

    if mode == "manual":
        pompa, servo, buzzer = manual_pompa, manual_servo, manual_buzzer

    return TelemetryPayload(
        jarak_cm=jarak,
        suhu=suhu,
        lembap=lembap,
        batas_bahaya=batas_bahaya,
        batas_siaga=batas_siaga,
        status=status,
        pompa=pompa,
        servo=servo,
        buzzer=buzzer,
        kamera=kamera,
        sensor_error=is_error,
        uptime_ms=(tick + 1) * 1000,
    )


def _get_offline_sim_snapshot(
    *,
    settings: Settings,
    storage: HistoryStorage,
    registry: ModelRegistry,
    preset: str,
    manual_jarak: float,
    record_to_db: bool,
) -> MqttSnapshot:
    state = st.session_state
    tick = int(state.get("sim_tick", 0))
    state["sim_tick"] = tick + 1

    telemetry = _build_simulated_telemetry(
        preset=preset,
        manual_jarak=manual_jarak,
        tick=tick,
        batas_override=state.get("sim_batas_bahaya"),
        mode=str(state.get("sim_mode", "auto")),
        manual_pompa=bool(state.get("sim_pompa", False)),
        manual_servo=int(state.get("sim_servo", 0)),
        manual_buzzer=bool(state.get("sim_buzzer", False)),
    )
    prediction = predict_telemetry(registry.get_bundle(), telemetry)

    if state.get("sim_ai_auto", False) and prediction is not None and not telemetry.is_sensor_error:
        cmd = actuator_targets_for_status(prediction.predicted_label)
        state["sim_mode"] = cmd.mode or "manual"
        state["sim_pompa"] = bool(cmd.pompa)
        state["sim_servo"] = int(cmd.servo or 0)
        state["sim_buzzer"] = bool(cmd.buzzer)
        telemetry = _build_simulated_telemetry(
            preset=preset,
            manual_jarak=manual_jarak,
            tick=tick,
            batas_override=state.get("sim_batas_bahaya"),
            mode="manual",
            manual_pompa=bool(cmd.pompa),
            manual_servo=int(cmd.servo or 0),
            manual_buzzer=bool(cmd.buzzer),
        )

    now_wall = datetime.now().astimezone()
    if record_to_db:
        storage.record_telemetry(
            telemetry,
            tinggi_tandon_cm=settings.tinggi_tandon_cm,
            prediction=prediction,
            recorded_at=now_wall,
        )

    return MqttSnapshot(
        broker_connected=True,
        broker_error=None,
        device_status="online",
        device_status_updated_at=now_wall,
        latest_telemetry=telemetry,
        last_telemetry_at=now_wall,
        last_telemetry_monotonic=time.monotonic(),
        invalid_payload_count=0,
        total_messages_received=tick + 1,
        latest_prediction=prediction,
    )


def _render_sidebar_controls() -> tuple[bool, str, float, bool]:
    with st.sidebar:
        st.header("⚙️ Mode Operasi")
        sim_mode = st.toggle(
            "🧪 Mode Simulasi Offline (Tanpa MQTT)",
            value=False,
            key="sidebar_sim_mode",
            help="Gunakan mode ini saat presentasi/uji tanpa koneksi broker atau ESP32.",
        )
        preset = "Otomatis (Naik-Turun)"
        manual_jarak = 55.0
        record_sim = False
        if sim_mode:
            preset = st.selectbox(
                "Skenario Simulasi",
                options=[
                    "Otomatis (Naik-Turun)",
                    "AMAN",
                    "SIAGA",
                    "BAHAYA",
                    "Sensor Error (999)",
                    "Atur Jarak Manual",
                ],
                key="sidebar_sim_preset",
            )
            if preset == "Atur Jarak Manual":
                manual_jarak = st.slider(
                    "Simulasi Jarak Air (cm)",
                    min_value=5.0,
                    max_value=120.0,
                    value=55.0,
                    step=1.0,
                    key="sidebar_sim_jarak",
                )
            record_sim = st.checkbox(
                "Simpan simulasi ke SQLite",
                value=False,
                key="sidebar_sim_record",
            )
        return sim_mode, preset, manual_jarak, record_sim


@st.fragment(run_every=1.0)
def render_live_monitoring_tab(
    service: MqttService,
    storage: HistoryStorage,
    registry: ModelRegistry,
    settings: Settings,
    *,
    sim_mode: bool,
    sim_preset: str,
    sim_manual_jarak: float,
    sim_record_db: bool,
) -> None:
    """Render panel pemantauan & kontrol real-time setiap 1 detik."""
    if sim_mode:
        st.info(
            "🧪 **Mode Simulasi Offline Aktif** — Data di bawah dibangkitkan secara lokal "
            "tanpa bergantung pada broker MQTT."
        )
        snapshot = _get_offline_sim_snapshot(
            settings=settings,
            storage=storage,
            registry=registry,
            preset=sim_preset,
            manual_jarak=sim_manual_jarak,
            record_to_db=sim_record_db,
        )
        ai_auto = bool(st.session_state.get("sim_ai_auto", False))

        def on_toggle_ai(enabled: bool) -> None:
            st.session_state["sim_ai_auto"] = enabled

        def on_send_cmd(cmd: ControlCommand) -> bool:
            if cmd.mode is not None:
                st.session_state["sim_mode"] = cmd.mode
                if cmd.mode == "auto":
                    st.session_state["sim_batas_bahaya"] = None
            if cmd.pompa is not None:
                st.session_state["sim_pompa"] = cmd.pompa
            if cmd.servo is not None:
                st.session_state["sim_servo"] = cmd.servo
            if cmd.buzzer is not None:
                st.session_state["sim_buzzer"] = cmd.buzzer
            if cmd.batas_bahaya is not None:
                st.session_state["sim_batas_bahaya"] = cmd.batas_bahaya
            storage.record_event(
                event_type="CONTROL_SIM",
                new_status="CMD_SENT",
                detail=f"Perintah simulasi: {cmd.to_json()}",
            )
            return True
    else:
        snapshot = service.get_snapshot()
        ai_auto = service.is_ai_auto_control_enabled()

        def on_toggle_ai(enabled: bool) -> None:
            service.set_ai_auto_control(enabled)

        def on_send_cmd(cmd: ControlCommand) -> bool:
            return service.publish_command(cmd, source="MANUAL")

    render_connection_bar(snapshot, settings)
    render_alerts(snapshot, settings)
    render_water_status_banner(snapshot.latest_telemetry, settings)
    render_ml_prediction_card(
        snapshot.latest_prediction,
        registry.get_bundle(),
        snapshot.latest_telemetry,
    )
    render_sensor_metrics(snapshot.latest_telemetry, settings)
    render_actuators(snapshot.latest_telemetry)
    render_control_panel(
        snapshot=snapshot,
        simulation_mode=sim_mode,
        ai_auto_enabled=ai_auto,
        on_toggle_ai_auto=on_toggle_ai,
        on_send_command=on_send_cmd,
    )


def main() -> None:
    """Fungsi utama dashboard HYDROSHIELD."""
    inject_theme()
    settings = get_app_settings()
    storage = get_history_storage(settings)
    registry = get_model_registry(settings)
    service = get_mqtt_service(settings, storage, registry)

    sim_mode, sim_preset, sim_manual_jarak, sim_record_db = _render_sidebar_controls()
    render_header(settings)

    tab_monitor, tab_history, tab_ml, tab_ai = st.tabs(
        [
            "📡 Monitoring & Kontrol",
            "📈 Grafik & Riwayat",
            "🧠 Dataset & Model ML",
            "💬 Asisten AI",
        ]
    )

    with tab_monitor:
        render_live_monitoring_tab(
            service,
            storage,
            registry,
            settings,
            sim_mode=sim_mode,
            sim_preset=sim_preset,
            sim_manual_jarak=sim_manual_jarak,
            sim_record_db=sim_record_db,
        )

    with tab_history:
        render_history_tab(storage)

    with tab_ml:
        render_ml_tab(storage, registry, settings)

    with tab_ai:
        snapshot = service.get_snapshot()
        telemetry = snapshot.latest_telemetry
        prediction = snapshot.latest_prediction
        if sim_mode and telemetry is None:
            telemetry = _build_simulated_telemetry(
                preset=sim_preset,
                manual_jarak=sim_manual_jarak,
                tick=int(st.session_state.get("sim_tick", 0)),
                batas_override=st.session_state.get("sim_batas_bahaya"),
                mode=str(st.session_state.get("sim_mode", "auto")),
                manual_pompa=bool(st.session_state.get("sim_pompa", False)),
                manual_servo=int(st.session_state.get("sim_servo", 0)),
                manual_buzzer=bool(st.session_state.get("sim_buzzer", False)),
            )
            prediction = predict_telemetry(registry.get_bundle(), telemetry)
        render_assistant_tab(
            settings=settings,
            storage=storage,
            telemetry=telemetry,
            prediction=prediction,
        )


if __name__ == "__main__":
    main()
