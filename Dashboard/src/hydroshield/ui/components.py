"""Komponen visualisasi Streamlit untuk kebutuhan F1-F6 (Fase 1)."""

from __future__ import annotations

import html
import time
from collections.abc import Callable

import plotly.graph_objects as go
import streamlit as st

from hydroshield.config import Settings
from hydroshield.ml.pipeline import LoadedModelBundle
from hydroshield.models import (
    ControlCommand,
    MqttSnapshot,
    PredictionResult,
    TelemetryPayload,
    calculate_water_level_percent,
)
from hydroshield.ui.theme import CUSTOM_CSS, get_status_style


def inject_theme() -> None:
    """Terapkan CSS tema dark biru air ke halaman Streamlit."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def format_uptime(uptime_ms: int) -> str:
    """Ubah milidetik uptime ESP32 menjadi teks yang mudah dibaca."""
    total_seconds = max(0, uptime_ms // 1000)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}j {minutes:02d}m {seconds:02d}d"
    if minutes > 0:
        return f"{minutes}m {seconds:02d}d"
    return f"{seconds}d"


def compute_gauge_steps(
    telemetry: TelemetryPayload | None,
    tinggi_tandon_cm: float,
) -> list[dict[str, object]]:
    """Hitung zona warna gauge berdasarkan batas siaga/bahaya aktif."""
    default_steps: list[dict[str, object]] = [
        {"range": [0, 50], "color": "rgba(14, 165, 233, 0.16)"},
        {"range": [50, 80], "color": "rgba(245, 158, 11, 0.20)"},
        {"range": [80, 100], "color": "rgba(239, 68, 68, 0.24)"},
    ]
    if telemetry is None or tinggi_tandon_cm <= 0:
        return default_steps

    siaga_pct = max(
        0.0,
        min(100.0, (tinggi_tandon_cm - telemetry.batas_siaga) / tinggi_tandon_cm * 100.0),
    )
    bahaya_pct = max(
        siaga_pct,
        min(100.0, (tinggi_tandon_cm - telemetry.batas_bahaya) / tinggi_tandon_cm * 100.0),
    )
    return [
        {"range": [0, round(siaga_pct, 1)], "color": "rgba(14, 165, 233, 0.16)"},
        {"range": [round(siaga_pct, 1), round(bahaya_pct, 1)], "color": "rgba(245, 158, 11, 0.20)"},
        {"range": [round(bahaya_pct, 1), 100], "color": "rgba(239, 68, 68, 0.24)"},
    ]


def render_header(settings: Settings) -> None:
    """Tampilkan topbar ringkas aplikasi HYDROSHIELD."""
    device_escaped = html.escape(settings.mqtt_device_id)
    topic_escaped = html.escape(settings.base_topic)
    st.markdown(
        f"""
        <div class="hs-topbar">
            <div class="hs-brand">
                <div class="hs-logo-badge">🌊</div>
                <div>
                    <div class="hs-title">HYDROSHIELD</div>
                    <div class="hs-subtitle">
                        Dashboard Pemantauan Ketinggian Air Real-Time
                    </div>
                </div>
            </div>
            <div class="hs-topic-chip">
                Perangkat: <strong>{device_escaped}</strong> &bull;
                Topic: <code>{topic_escaped}</code>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_connection_bar(snapshot: MqttSnapshot, settings: Settings) -> None:
    """F1: Tampilkan status koneksi broker MQTT dan status perangkat."""
    now_mono = time.monotonic()
    elapsed = snapshot.seconds_since_telemetry(now_mono)
    is_stale = snapshot.is_data_stale(now_mono, settings.stale_timeout_s)

    if snapshot.broker_connected:
        broker_cls = "hs-pill-ok"
        broker_text = (
            f"🟢 Broker Terhubung ({html.escape(settings.mqtt_broker_host)}:"
            f"{settings.mqtt_broker_port})"
        )
    else:
        broker_cls = "hs-pill-err"
        broker_text = (
            f"🔴 Broker Terputus ({html.escape(settings.mqtt_broker_host)}:"
            f"{settings.mqtt_broker_port})"
        )

    if snapshot.device_status == "online":
        dev_cls = "hs-pill-ok"
        dev_text = "🟢 Perangkat: Online"
    elif snapshot.device_status == "offline":
        dev_cls = "hs-pill-err"
        dev_text = "🔴 Perangkat: Offline (LWT)"
    else:
        dev_cls = "hs-pill-warn"
        dev_text = "🟡 Perangkat: Belum Terdeteksi"

    if snapshot.last_telemetry_at is None:
        fresh_cls = "hs-pill-info"
        fresh_text = "⏳ Telemetry: Menunggu data"
    elif is_stale:
        fresh_cls = "hs-pill-warn"
        fresh_text = f"🟠 Data Basi ({elapsed:.1f} dtk lalu)"
    else:
        waktu = snapshot.last_telemetry_at.strftime("%H:%M:%S")
        fresh_cls = "hs-pill-info"
        fresh_text = f"🔄 Update: {waktu} ({elapsed:.1f} dtk lalu)"

    invalid_pill = ""
    if snapshot.invalid_payload_count > 0:
        invalid_pill = (
            f'<span class="hs-pill hs-pill-warn">'
            f"⚠️ Payload Dibuang: {snapshot.invalid_payload_count}</span>"
        )

    st.markdown(
        f"""
        <div class="hs-status-strip">
            <div class="hs-badge-row">
                <span class="hs-pill {broker_cls}">{broker_text}</span>
                <span class="hs-pill {dev_cls}">{dev_text}</span>
                <span class="hs-pill {fresh_cls}">{fresh_text}</span>
                {invalid_pill}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not snapshot.broker_connected and snapshot.broker_error:
        st.caption(f"Detail koneksi broker: {snapshot.broker_error}")


def render_alerts(snapshot: MqttSnapshot, settings: Settings) -> None:
    """F5 & F6: Tampilkan banner peringatan BAHAYA, sensor error, offline, dan data basi."""
    now_mono = time.monotonic()
    telemetry = snapshot.latest_telemetry

    if not snapshot.broker_connected:
        st.error(
            "⚠️ **Koneksi ke broker MQTT terputus.** Aplikasi mencoba menyambung ulang otomatis."
        )

    if snapshot.device_status == "offline":
        st.warning(
            "📴 **Perangkat ESP32 berstatus OFFLINE** (Last Will & Testament). "
            "Periksa daya dan koneksi Wi-Fi/MQTT alat."
        )

    if snapshot.is_data_stale(now_mono, settings.stale_timeout_s):
        elapsed = snapshot.seconds_since_telemetry(now_mono)
        assert elapsed is not None
        st.warning(
            f"⏱️ **DATA BASI!** Tidak ada telemetry baru selama **{elapsed:.1f} detik** "
            f"(batas toleransi: {settings.stale_timeout_s:.1f} detik). "
            "Nilai di bawah ini adalah data terakhir yang tersimpan."
        )

    if telemetry is None:
        return

    if telemetry.is_sensor_error:
        st.error(
            "🔧 **PERINGATAN SENSOR ERROR!** Sensor ultrasonik mengalami timeout "
            f"(jarak = {telemetry.jarak_cm:.1f} cm). Level air tidak dapat dihitung "
            "dan kondisi tidak boleh dianggap aman."
        )

    if telemetry.status == "BAHAYA":
        st.error(
            f"🚨 **PERINGATAN BAHAYA!** Ketinggian air kritis "
            f"(jarak permukaan {telemetry.jarak_cm:.1f} cm <= batas bahaya "
            f"{telemetry.batas_bahaya} cm). Segera lakukan tindakan pengamanan!"
        )
    elif telemetry.status == "SIAGA":
        st.warning(
            f"⚠️ **STATUS SIAGA:** Jarak permukaan air {telemetry.jarak_cm:.1f} cm "
            f"berada di bawah batas siaga ({telemetry.batas_siaga} cm)."
        )

    if telemetry.suhu is None or telemetry.lembap is None:
        st.warning("🌡️ **Gangguan Sensor DHT11:** Data suhu atau kelembapan bernilai null (error).")


def render_water_status_banner(telemetry: TelemetryPayload | None, settings: Settings) -> None:
    """F2: Tampilkan kartu status air utama dengan warna, ikon, dan ringkasan cepat."""
    if telemetry is None:
        style = get_status_style(None)
        uptime_text = "—"
        tandon_text = f"{settings.tinggi_tandon_cm:.0f} cm"
        firmware_note = ""
    else:
        style = get_status_style(telemetry.status, is_sensor_error=telemetry.is_sensor_error)
        uptime_text = format_uptime(telemetry.uptime_ms)
        tandon_text = f"{settings.tinggi_tandon_cm:.0f} cm"
        if telemetry.is_sensor_error:
            escaped_status = html.escape(telemetry.status)
            firmware_note = f" &bull; Status firmware terakhir: <strong>{escaped_status}</strong>"
        else:
            firmware_note = ""

    st.markdown(
        f"""
        <div class="hs-status-hero"
             style="background:{style.bg_color}; border-color:{style.border_color};">
            <div>
                <div class="hs-hero-eyebrow">Status Kondisi Air</div>
                <div class="hs-status-label" style="color:{style.color};">
                    {style.icon} {style.label}
                </div>
                <div class="hs-hero-desc">{style.description}{firmware_note}</div>
            </div>
            <div class="hs-hero-meta">
                <div class="hs-mini-stat">
                    <div class="hs-mini-label">Uptime Alat</div>
                    <div class="hs-mini-value">{uptime_text}</div>
                </div>
                <div class="hs-mini-stat">
                    <div class="hs-mini-label">Tinggi Tandon</div>
                    <div class="hs-mini-value">{tandon_text}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def build_water_level_gauge(
    level_percent: float | None,
    telemetry: TelemetryPayload | None,
    tinggi_tandon_cm: float = 120.0,
) -> go.Figure:
    """Bangun grafik Plotly gauge untuk persentase level air."""
    if level_percent is None or telemetry is None:
        value = 0.0
        number_suffix = ""
        title_text = "Level Air (%)"
        bar_color = "#64748B"
    else:
        value = round(level_percent, 1)
        number_suffix = "%"
        title_text = "Level Air (%)"
        style = get_status_style(telemetry.status, is_sensor_error=telemetry.is_sensor_error)
        bar_color = style.color

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=value,
            number={"suffix": number_suffix, "font": {"size": 38, "color": "#F0F9FF"}},
            title={"text": title_text, "font": {"size": 15, "color": "#93C5FD"}},
            gauge={
                "axis": {
                    "range": [0, 100],
                    "tickwidth": 1,
                    "tickcolor": "#7DD3FC",
                    "tickfont": {"color": "#BAE6FD", "size": 11},
                },
                "bar": {"color": bar_color, "thickness": 0.36},
                "bgcolor": "rgba(6, 18, 30, 0.72)",
                "borderwidth": 1,
                "bordercolor": "rgba(56, 189, 248, 0.30)",
                "steps": compute_gauge_steps(telemetry, tinggi_tandon_cm),
            },
        )
    )
    fig.update_layout(
        paper_bgcolor="rgba(12, 33, 54, 0.86)",
        font={"color": "#E6F4FA"},
        margin={"t": 44, "b": 12, "l": 22, "r": 22},
        height=248,
    )
    return fig


def _kpi_card_html(label: str, value: str, hint: str, *, warn: bool = False) -> str:
    extra_cls = " hs-kpi-card-warn" if warn else ""
    return (
        f'<div class="hs-kpi-card{extra_cls}">'
        f'<div class="hs-kpi-label">{html.escape(label)}</div>'
        f'<div class="hs-kpi-value">{html.escape(value)}</div>'
        f'<div class="hs-kpi-hint">{html.escape(hint)}</div>'
        "</div>"
    )


def render_sensor_metrics(telemetry: TelemetryPayload | None, settings: Settings) -> None:
    """F3: Tampilkan gauge level air, jarak, suhu, kelembapan, dan batas."""
    st.markdown(
        '<div class="hs-section-title">📊 Pembacaan Sensor &amp; Batas</div>',
        unsafe_allow_html=True,
    )
    col_gauge, col_metrics = st.columns([1.05, 1.95], gap="medium")

    level_percent = (
        calculate_water_level_percent(telemetry, settings.tinggi_tandon_cm)
        if telemetry is not None
        else None
    )

    with col_gauge:
        fig = build_water_level_gauge(level_percent, telemetry, settings.tinggi_tandon_cm)
        st.plotly_chart(fig, width="stretch", key="water_level_gauge")
        if telemetry is None:
            st.caption("Menunggu pembacaan level air pertama dari sensor.")
        elif level_percent is None:
            st.caption("Level air tidak dihitung karena sensor jarak sedang error.")
        else:
            st.caption(
                f"Terisi **{level_percent:.1f}%** dari tinggi tandon "
                f"{settings.tinggi_tandon_cm:.0f} cm"
            )

    with col_metrics:
        if telemetry is None:
            cards = [
                _kpi_card_html("Jarak ke Air", "—", "Ultrasonik HC-SR04"),
                _kpi_card_html("Level Air", "—", "Persentase isi tandon"),
                _kpi_card_html("Suhu Udara", "—", "Sensor DHT11"),
                _kpi_card_html("Kelembapan", "—", "Sensor DHT11"),
                _kpi_card_html("Batas Bahaya", "—", "Ambang potensiometer"),
                _kpi_card_html("Batas Siaga", "—", "Batas bahaya + 15 cm"),
            ]
        else:
            jarak_val = "Error" if telemetry.is_sensor_error else f"{telemetry.jarak_cm:.1f} cm"
            jarak_hint = (
                f"Timeout ({telemetry.jarak_cm:.0f} cm)"
                if telemetry.is_sensor_error
                else "Jarak sensor ke permukaan"
            )
            level_val = "N/A" if level_percent is None else f"{level_percent:.1f}%"
            level_hint = (
                "Tidak dihitung (sensor error)"
                if level_percent is None
                else f"Acuan {settings.tinggi_tandon_cm:.0f} cm"
            )
            suhu_val = "Error" if telemetry.suhu is None else f"{telemetry.suhu:.1f} °C"
            lembap_val = "Error" if telemetry.lembap is None else f"{telemetry.lembap:.0f}%"

            cards = [
                _kpi_card_html(
                    "Jarak ke Air", jarak_val, jarak_hint, warn=telemetry.is_sensor_error
                ),
                _kpi_card_html("Level Air", level_val, level_hint, warn=level_percent is None),
                _kpi_card_html(
                    "Suhu Udara",
                    suhu_val,
                    "DHT11 bermasalah" if telemetry.suhu is None else "Suhu sekitar alat",
                    warn=telemetry.suhu is None,
                ),
                _kpi_card_html(
                    "Kelembapan",
                    lembap_val,
                    "DHT11 bermasalah" if telemetry.lembap is None else "Kelembapan relatif",
                    warn=telemetry.lembap is None,
                ),
                _kpi_card_html(
                    "Batas Bahaya",
                    f"<= {telemetry.batas_bahaya} cm",
                    "Pompa & alarm aktif",
                ),
                _kpi_card_html(
                    "Batas Siaga",
                    f"<= {telemetry.batas_siaga} cm",
                    "Pintu air buka 45°",
                ),
            ]

        st.markdown(
            f'<div class="hs-kpi-grid">{"".join(cards)}</div>',
            unsafe_allow_html=True,
        )


def _servo_details(angle: int) -> tuple[str, str]:
    if angle == 0:
        return "0° (Tutup)", "Katup pintu air tertutup"
    if angle == 45:
        return "45° (Setengah)", "Katup terbuka setengah"
    if angle == 90:
        return "90° (Penuh)", "Katup terbuka penuh"
    return f"{angle}°", "Posisi servo kustom"


def render_actuators(telemetry: TelemetryPayload | None) -> None:
    """F4: Tampilkan status aktuator (pompa, servo, buzzer, kamera)."""
    st.markdown(
        '<div class="hs-section-title">⚙️ Status Aktuator</div>',
        unsafe_allow_html=True,
    )
    cols = st.columns(4, gap="medium")

    if telemetry is None:
        items = [
            ("Pompa Air", "💧 —", "#94A3B8", "Menunggu telemetry", ""),
            ("Servo Pintu Air", "🚪 —", "#94A3B8", "Menunggu telemetry", ""),
            ("Buzzer", "🔔 —", "#94A3B8", "Menunggu telemetry", ""),
            ("Kamera", "📷 —", "#94A3B8", "Menunggu telemetry", ""),
        ]
    else:
        servo_state, servo_sub = _servo_details(telemetry.servo)
        items = [
            (
                "Pompa Air",
                "💧 MENYALA" if telemetry.pompa else "💧 MATI",
                "#38BDF8" if telemetry.pompa else "#94A3B8",
                "Relay pompa aktif" if telemetry.pompa else "Relay pompa nonaktif",
                " hs-actuator-active" if telemetry.pompa else "",
            ),
            (
                "Servo Pintu Air",
                f"🚪 {servo_state}",
                "#38BDF8" if telemetry.servo > 0 else "#34D399",
                servo_sub,
                " hs-actuator-active" if telemetry.servo > 0 else "",
            ),
            (
                "Buzzer",
                "🔔 BUNYI" if telemetry.buzzer else "🔔 MATI",
                "#F87171" if telemetry.buzzer else "#94A3B8",
                "Alarm peringatan aktif" if telemetry.buzzer else "Alarm dalam kondisi diam",
                " hs-actuator-danger" if telemetry.buzzer else "",
            ),
            (
                "Kamera",
                "📷 AKTIF" if telemetry.kamera else "📷 STANDBY",
                "#38BDF8" if telemetry.kamera else "#94A3B8",
                "Memicu tangkapan ESP32-CAM" if telemetry.kamera else "Menunggu pemicu foto",
                " hs-actuator-active" if telemetry.kamera else "",
            ),
        ]

    for col, (title, state_text, color, sub_text, card_cls) in zip(cols, items, strict=True):
        with col:
            st.markdown(
                f"""
                <div class="hs-actuator-card{card_cls}">
                    <div class="hs-actuator-title">{title}</div>
                    <div class="hs-actuator-state" style="color:{color};">{state_text}</div>
                    <div class="hs-actuator-sub">{sub_text}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_ml_prediction_card(
    prediction: PredictionResult | None,
    bundle: LoadedModelBundle | None,
    telemetry: TelemetryPayload | None,
) -> None:
    """Tampilkan hasil prediksi model Machine Learning beserta confidence score."""
    st.markdown(
        '<div class="hs-section-title">🤖 Prediksi Model Machine Learning (Live AI)</div>',
        unsafe_allow_html=True,
    )

    if bundle is None:
        st.info(
            "Model ML belum dimuat. Buka tab **Dataset & Model ML** untuk melatih "
            "model dari data sensor."
        )
        return

    if bundle.evaluation.is_simulated_baseline:
        st.caption(
            "⚠️ Model aktif saat ini menggunakan *baseline simulasi awal*. "
            "Rekam minimal 150 baris data real dari ESP32 di tab **Dataset & Model ML** "
            "lalu latih ulang."
        )

    if telemetry is None:
        st.markdown(
            """
            <div class="hs-panel">
                <span style="color:#94A3B8;">
                    Menunggu data telemetry masuk untuk menjalankan prediksi model AI...
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    if telemetry.is_sensor_error or prediction is None:
        st.markdown(
            """
            <div class="hs-panel" style="border-color:rgba(251, 146, 60, 0.55);">
                <strong style="color:#FB923C;">🔧 Prediksi AI Ditangguhkan</strong><br>
                <span style="color:#CBD5E1; font-size:0.9rem;">
                    Sensor ultrasonik sedang error / timeout sehingga fitur jarak tidak valid.
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    style = get_status_style(prediction.predicted_label)
    conf_pct = prediction.confidence * 100.0
    col_pred, col_probs = st.columns([1.1, 1.9], gap="medium")

    with col_pred:
        escaped_model = html.escape(prediction.model_name)
        escaped_label = html.escape(prediction.predicted_label)
        st.markdown(
            f"""
            <div class="hs-panel" style="border-color:{style.border_color};">
                <div class="hs-kpi-label">Prediksi Status AI ({escaped_model})</div>
                <div style="font-size:1.7rem; font-weight:800; color:{style.color};
                            margin:0.3rem 0;">
                    {style.icon} {escaped_label}
                </div>
                <div class="hs-kpi-hint">
                    Confidence Score: <strong style="color:#F0F9FF;">{conf_pct:.1f}%</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_probs:
        with st.container(border=True):
            st.caption("Distribusi Probabilitas Kelas")
            for label in ("AMAN", "SIAGA", "BAHAYA"):
                prob = prediction.probabilities.get(label, 0.0)
                st.progress(
                    min(1.0, max(0.0, prob)),
                    text=f"{label}: {prob * 100:.1f}%",
                )


def render_control_panel(
    *,
    snapshot: MqttSnapshot,
    simulation_mode: bool,
    ai_auto_enabled: bool,
    on_toggle_ai_auto: Callable[[bool], None],
    on_send_command: Callable[[ControlCommand], bool],
) -> None:
    """F9 & F10: Panel kontrol aktuator, batas bahaya, dan trigger otomatis prediksi AI."""
    st.markdown(
        '<div class="hs-section-title">🎛️ Kontrol Perangkat &amp; Trigger AI</div>',
        unsafe_allow_html=True,
    )

    device_ready = simulation_mode or (
        snapshot.broker_connected and snapshot.device_status == "online"
    )
    if not device_ready:
        st.warning(
            "Kontrol jarak jauh dinonaktifkan sementara karena broker terputus atau perangkat "
            "berstatus belum online."
        )

    ai_col, info_col = st.columns([1.4, 1.6], gap="medium")
    with ai_col:
        new_ai_auto = st.toggle(
            "🤖 Aktifkan Kontrol Otomatis dari Prediksi Model AI",
            value=ai_auto_enabled,
            key="toggle_ai_auto_control",
            help=(
                "Saat aktif, dashboard otomatis mengirim perintah MQTT (cmd) ke pompa, servo, "
                "dan buzzer setiap kali prediksi model ML berubah."
            ),
        )
        if new_ai_auto != ai_auto_enabled:
            on_toggle_ai_auto(new_ai_auto)
            st.toast(
                "Kontrol otomatis berbasis AI diaktifkan."
                if new_ai_auto
                else "Kontrol otomatis berbasis AI dimatikan."
            )

    with info_col:
        if new_ai_auto:
            st.success("Pipeline aktif: **Sensor → Prediksi ML → Perintah Aktuator (cmd)**.")
        else:
            st.caption(
                "Mode standar: aktuator mengikuti firmware ESP32 atau perintah manual di bawah."
            )

    telemetry = snapshot.latest_telemetry
    default_batas = telemetry.batas_bahaya if telemetry is not None else 30
    default_batas = max(10, min(100, default_batas))

    col_manual, col_threshold = st.columns([1.45, 1.0], gap="medium")

    with col_manual:
        with st.container(border=True):
            st.markdown("**Kontrol Mode & Aktuator Manual (F9)**")
            c1, c2 = st.columns(2)
            with c1:
                mode = st.radio(
                    "Mode Operasi",
                    options=["auto", "manual"],
                    horizontal=True,
                    key="ctrl_mode",
                )
                servo_angle = st.selectbox(
                    "Sudut Servo Pintu Air",
                    options=[0, 45, 90],
                    format_func=lambda x: f"{x}°",
                    key="ctrl_servo",
                    disabled=(mode == "auto"),
                )
            with c2:
                pompa_on = st.toggle("Pompa Air ON", key="ctrl_pompa", disabled=(mode == "auto"))
                buzzer_on = st.toggle(
                    "Buzzer Alarm ON", key="ctrl_buzzer", disabled=(mode == "auto")
                )

            confirm_manual = st.checkbox(
                "Konfirmasi kirim perintah kontrol ke perangkat",
                key="confirm_manual_cmd",
            )
            if st.button(
                "Kirim Perintah Kontrol",
                type="primary",
                disabled=(not device_ready or not confirm_manual),
                key="btn_send_manual_cmd",
            ):
                cmd = (
                    ControlCommand(mode="auto")
                    if mode == "auto"
                    else ControlCommand(
                        mode="manual",
                        pompa=pompa_on,
                        servo=int(servo_angle),
                        buzzer=buzzer_on,
                    )
                )
                if on_send_command(cmd):
                    st.success(f"Perintah terkirim: `{cmd.to_json()}`")
                else:
                    st.error("Gagal mengirim perintah kontrol ke broker MQTT.")

    with col_threshold:
        with st.container(border=True):
            st.markdown("**Override Batas Bahaya (F10)**")
            new_batas = st.slider(
                "Batas Bahaya (cm)",
                min_value=10,
                max_value=100,
                value=default_batas,
                key="ctrl_batas_bahaya",
            )
            st.caption(f"Batas siaga otomatis: **{new_batas + 15} cm**")
            confirm_batas = st.checkbox(
                "Konfirmasi ubah batas bahaya",
                key="confirm_batas_cmd",
            )
            if st.button(
                "Terapkan Batas Bahaya",
                disabled=(not device_ready or not confirm_batas),
                key="btn_send_batas_cmd",
            ):
                cmd = ControlCommand(batas_bahaya=int(new_batas))
                if on_send_command(cmd):
                    st.success(f"Batas bahaya baru dikirim: `{cmd.to_json()}`")
                else:
                    st.error("Gagal mengirim batas bahaya ke broker MQTT.")
