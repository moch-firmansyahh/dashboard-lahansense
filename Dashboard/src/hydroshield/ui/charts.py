"""Komponen grafik historis, log kejadian SQLite, dan ekspor CSV (F7, F8, F11)."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from hydroshield.storage import HistoryStorage


def render_history_tab(storage: HistoryStorage) -> None:
    """Render tab Grafik Historis & Log Kejadian berbasis SQLite."""
    top_col, btn_col = st.columns([3.0, 1.0])
    with top_col:
        st.subheader("📈 Grafik Historis & Log Kejadian")
    with btn_col:
        if st.button("🔄 Muat Ulang Data", width="stretch", key="btn_refresh_history"):
            st.rerun()

    col_win, col_limit = st.columns([1.2, 1.2])
    with col_win:
        window_choice = st.selectbox(
            "Rentang Waktu",
            options=[
                ("5 Menit Terakhir", 5),
                ("15 Menit Terakhir", 15),
                ("1 Jam Terakhir", 60),
                ("Semua Data", None),
            ],
            format_func=lambda item: item[0],
            index=1,
            key="history_window",
        )
    with col_limit:
        max_points = st.selectbox(
            "Maksimum Titik Grafik",
            options=[120, 300, 600, 1200],
            index=1,
            key="history_limit",
        )

    df = storage.get_recent_telemetry(limit=int(max_points), minutes=window_choice[1])
    total_saved = storage.get_total_telemetry_count()
    st.caption(f"Total rekaman tersimpan di SQLite: **{total_saved}** baris.")

    if df.empty:
        st.info(
            "Belum ada data historis yang tersimpan. Nyalakan ESP32, simulator, "
            "atau aktifkan Mode Simulasi Offline di sidebar."
        )
    else:
        valid_df = df[df["sensor_error"] == 0]

        fig_dist = go.Figure()
        if not valid_df.empty:
            fig_dist.add_trace(
                go.Scatter(
                    x=valid_df["recorded_at"],
                    y=valid_df["jarak_cm"],
                    mode="lines+markers",
                    name="Jarak ke Air (cm)",
                    line={"color": "#38BDF8", "width": 2.5},
                    marker={"size": 4},
                )
            )
            latest_bahaya = float(valid_df["batas_bahaya"].iloc[-1])
            latest_siaga = float(valid_df["batas_siaga"].iloc[-1])
            fig_dist.add_hline(
                y=latest_bahaya,
                line_dash="dash",
                line_color="#F87171",
                annotation_text=f"Batas Bahaya ({latest_bahaya:.0f} cm)",
            )
            fig_dist.add_hline(
                y=latest_siaga,
                line_dash="dot",
                line_color="#FBBF24",
                annotation_text=f"Batas Siaga ({latest_siaga:.0f} cm)",
            )
        fig_dist.update_layout(
            title="Tren Jarak Permukaan Air (cm)",
            paper_bgcolor="rgba(12, 33, 54, 0.86)",
            plot_bgcolor="rgba(6, 18, 30, 0.65)",
            font={"color": "#E6F4FA"},
            xaxis_title="Waktu",
            yaxis_title="Jarak (cm)",
            height=320,
            margin={"t": 44, "b": 28, "l": 45, "r": 20},
        )
        st.plotly_chart(fig_dist, width="stretch", key="chart_jarak_history")

        col_c1, col_c2 = st.columns(2, gap="medium")
        with col_c1:
            fig_lvl = go.Figure()
            if not valid_df.empty:
                fig_lvl.add_trace(
                    go.Scatter(
                        x=valid_df["recorded_at"],
                        y=valid_df["level_air_persen"],
                        mode="lines",
                        name="Level Air (%)",
                        fill="tozeroy",
                        line={"color": "#0EA5E9", "width": 2.5},
                        fillcolor="rgba(14, 165, 233, 0.18)",
                    )
                )
            fig_lvl.update_layout(
                title="Tren Level Air (%)",
                paper_bgcolor="rgba(12, 33, 54, 0.86)",
                plot_bgcolor="rgba(6, 18, 30, 0.65)",
                font={"color": "#E6F4FA"},
                yaxis={"range": [0, 105], "title": "Level (%)"},
                height=280,
                margin={"t": 44, "b": 28, "l": 45, "r": 20},
            )
            st.plotly_chart(fig_lvl, width="stretch", key="chart_level_history")

        with col_c2:
            fig_env = go.Figure()
            fig_env.add_trace(
                go.Scatter(
                    x=df["recorded_at"],
                    y=df["suhu"],
                    mode="lines",
                    name="Suhu (°C)",
                    line={"color": "#FB923C", "width": 2.2},
                )
            )
            fig_env.add_trace(
                go.Scatter(
                    x=df["recorded_at"],
                    y=df["lembap"],
                    mode="lines",
                    name="Kelembapan (%)",
                    line={"color": "#34D399", "width": 2.2},
                )
            )
            fig_env.update_layout(
                title="Tren Suhu & Kelembapan (DHT11)",
                paper_bgcolor="rgba(12, 33, 54, 0.86)",
                plot_bgcolor="rgba(6, 18, 30, 0.65)",
                font={"color": "#E6F4FA"},
                height=280,
                margin={"t": 44, "b": 28, "l": 45, "r": 20},
            )
            st.plotly_chart(fig_env, width="stretch", key="chart_env_history")

    st.divider()
    st.subheader("📝 Log Kejadian & Ekspor CSV (F8)")

    col_filter, col_dl = st.columns([2.0, 1.0])
    with col_filter:
        status_filter = st.selectbox(
            "Filter Status Kejadian",
            options=["SEMUA", "AMAN", "SIAGA", "BAHAYA", "REC MANUAL", "SENSOR ERROR", "CMD_SENT"],
            key="event_status_filter",
        )
    events_df = storage.get_event_logs(limit=250, status_filter=status_filter)

    with col_dl:
        st.write("")
        csv_bytes = storage.export_events_csv(limit=2000)
        st.download_button(
            "⬇️ Unduh Log Kejadian (.csv)",
            data=csv_bytes,
            file_name="hydroshield_event_logs.csv",
            mime="text/csv",
            width="stretch",
            key="dl_events_csv",
        )

    if events_df.empty:
        st.info("Belum ada catatan kejadian untuk filter ini.")
    else:
        st.dataframe(events_df, width="stretch", hide_index=True)
