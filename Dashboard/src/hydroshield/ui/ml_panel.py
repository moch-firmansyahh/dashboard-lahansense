"""Panel Dataset Sensor Real dan Training/Evaluasi Model ML scikit-learn."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from hydroshield.config import Settings
from hydroshield.ml.pipeline import (
    ML_CLASSES,
    DatasetValidationError,
    ModelEvaluation,
    ModelRegistry,
    generate_baseline_demo_dataset,
    train_and_evaluate,
)
from hydroshield.storage import HistoryStorage


def _render_confusion_matrix_chart(evaluation: ModelEvaluation) -> None:
    fig = go.Figure(
        data=go.Heatmap(
            z=evaluation.confusion_matrix,
            x=evaluation.labels,
            y=evaluation.labels,
            text=evaluation.confusion_matrix,
            texttemplate="%{text}",
            colorscale="Blues",
            showscale=True,
        )
    )
    fig.update_layout(
        title="Confusion Matrix (Data Uji)",
        xaxis_title="Prediksi Model",
        yaxis_title="Label Aktual",
        yaxis={"autorange": "reversed"},
        paper_bgcolor="rgba(12, 33, 54, 0.86)",
        plot_bgcolor="rgba(6, 18, 30, 0.65)",
        font={"color": "#E6F4FA"},
        height=340,
        margin={"t": 48, "b": 42, "l": 55, "r": 25},
    )
    st.plotly_chart(fig, width="stretch", key="ml_confusion_matrix")


def render_ml_tab(
    storage: HistoryStorage,
    registry: ModelRegistry,
    settings: Settings,
) -> None:
    """Render tab Pengumpulan Dataset & Training/Evaluasi Model ML Stage 3."""
    st.subheader("🧠 Dataset Sensor & Model Machine Learning (Scikit-Learn)")

    dataset_bytes, total_rows, class_counts = storage.export_ml_dataset_csv()

    with st.container(border=True):
        st.markdown("**1. Pengumpulan Dataset Sensor Berlabel (Syarat: >= 150 baris, >= 3 kelas)**")
        progress_val = min(1.0, total_rows / 150.0)
        st.progress(progress_val, text=f"Terkumpul di SQLite: {total_rows} / 150 baris valid")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Data Valid", f"{total_rows} baris")
        c2.metric("Kelas AMAN", f"{class_counts.get('AMAN', 0)}")
        c3.metric("Kelas SIAGA", f"{class_counts.get('SIAGA', 0)}")
        c4.metric("Kelas BAHAYA", f"{class_counts.get('BAHAYA', 0)}")

        btn_save, btn_dl = st.columns(2)
        with btn_save:
            if st.button(
                f"💾 Simpan ke {settings.dataset_path}",
                disabled=(total_rows == 0),
                width="stretch",
                key="btn_save_dataset_file",
            ):
                target = Path(settings.dataset_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(dataset_bytes)
                st.success(f"Dataset berlabel tersimpan ke `{target}` ({total_rows} baris).")

        with btn_dl:
            st.download_button(
                "⬇️ Unduh Dataset CSV Berlabel",
                data=dataset_bytes,
                file_name="hydroshield_sensor_dataset.csv",
                mime="text/csv",
                disabled=(total_rows == 0),
                width="stretch",
                key="btn_download_dataset_csv",
            )

    with st.container(border=True):
        st.markdown("**2. Training & Evaluasi Model Klasifikasi**")
        col_src, col_alg = st.columns([1.4, 1.0])
        with col_src:
            source_option = st.radio(
                "Sumber Dataset Training",
                options=[
                    "Data Terekam SQLite (Real Sensor)",
                    "Upload File CSV",
                    "Dataset Simulasi Awal (Demo)",
                ],
                horizontal=False,
                key="ml_dataset_source",
            )
        with col_alg:
            algo = st.selectbox(
                "Algoritma Scikit-Learn",
                options=["random_forest", "decision_tree", "logistic_regression"],
                format_func=lambda x: {
                    "random_forest": "Random Forest Classifier",
                    "decision_tree": "Decision Tree Classifier",
                    "logistic_regression": "Logistic Regression",
                }[x],
                key="ml_algorithm_choice",
            )

        uploaded_file = None
        if source_option == "Upload File CSV":
            uploaded_file = st.file_uploader(
                "Pilih file CSV (wajib: jarak_cm, label; opsional: suhu, lembap, batas_bahaya)",
                type=["csv"],
                key="ml_csv_uploader",
            )

        if st.button("🚀 Latih & Evaluasi Model Sekarang", type="primary", key="btn_train_ml"):
            try:
                if source_option == "Data Terekam SQLite (Real Sensor)":
                    df_train = storage.export_ml_dataset_dataframe()
                    source_name = "Rekaman Sensor SQLite (Real)"
                    is_demo = False
                elif source_option == "Upload File CSV":
                    if uploaded_file is None:
                        raise DatasetValidationError("Pilih file CSV terlebih dahulu.")
                    df_train = pd.read_csv(uploaded_file)
                    source_name = f"CSV Upload ({uploaded_file.name})"
                    is_demo = False
                else:
                    df_train = generate_baseline_demo_dataset()
                    source_name = "Dataset Simulasi Awal (Demo)"
                    is_demo = True

                bundle = train_and_evaluate(
                    df_train,
                    algorithm=algo,
                    source_dataset=source_name,
                    is_simulated_baseline=is_demo,
                    min_rows=150,
                )
                saved = registry.set_bundle(bundle)
                st.success(f"Model berhasil dilatih dan disimpan ke `{saved}`!")
            except DatasetValidationError as exc:
                st.error(f"Dataset belum memenuhi syarat: {exc}")
            except Exception as exc:
                st.error(f"Gagal melatih model: {exc}")

    active_bundle = registry.get_bundle()
    st.divider()
    st.markdown("**3. Metrik Evaluasi Model Aktif**")
    if active_bundle is None:
        st.info("Belum ada model aktif. Latih model di bagian atas untuk melihat metrik evaluasi.")
        return

    ev = active_bundle.evaluation
    if ev.is_simulated_baseline:
        st.warning(
            "Model aktif dilatih dari **Dataset Simulasi Awal (Demo)**. "
            "Untuk penilaian final Stage 3, kumpulkan >= 150 baris data sensor real dari ESP32 "
            "lalu latih ulang dari SQLite atau CSV real."
        )
    else:
        st.success(
            f"Model aktif menggunakan dataset: **{ev.source_dataset}** "
            f"({ev.dataset_rows} baris, dilatih pada {ev.trained_at})."
        )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Accuracy", f"{ev.accuracy * 100:.2f}%")
    m2.metric("Precision (Weighted)", f"{ev.precision_weighted * 100:.2f}%")
    m3.metric("Recall (Weighted)", f"{ev.recall_weighted * 100:.2f}%")
    m4.metric("F1-Score (Weighted)", f"{ev.f1_weighted * 100:.2f}%")

    col_cm, col_rep = st.columns([1.15, 1.15], gap="medium")
    with col_cm:
        _render_confusion_matrix_chart(ev)
    with col_rep:
        st.markdown("**Laporan Evaluasi per Kelas**")
        rows = []
        for cls in ML_CLASSES:
            stats = ev.per_class_report.get(cls, {})
            rows.append(
                {
                    "Kelas": cls,
                    "Precision": f"{stats.get('precision', 0.0) * 100:.1f}%",
                    "Recall": f"{stats.get('recall', 0.0) * 100:.1f}%",
                    "F1-Score": f"{stats.get('f1-score', 0.0) * 100:.1f}%",
                    "Support (Uji)": int(stats.get("support", 0)),
                    "Total Dataset": ev.class_distribution.get(cls, 0),
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption(
            f"Algoritma: **{ev.model_name}** &bull; Train: **{ev.train_rows}** baris &bull; "
            f"Test: **{ev.test_rows}** baris"
        )
