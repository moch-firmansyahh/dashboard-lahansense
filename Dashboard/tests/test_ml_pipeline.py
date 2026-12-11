"""Unit test untuk pipeline Machine Learning scikit-learn HYDROSHIELD."""

from __future__ import annotations

from pathlib import Path

import pytest

from hydroshield.ml.pipeline import (
    DatasetValidationError,
    ModelRegistry,
    generate_baseline_demo_dataset,
    predict_telemetry,
    train_and_evaluate,
)
from hydroshield.models import TelemetryPayload


def test_train_evaluate_save_load_and_predict(tmp_path: Path) -> None:
    """Pipeline training menghasilkan metrik valid, tersimpan, dan bisa memprediksi live."""
    df = generate_baseline_demo_dataset(rows_per_class=60, seed=7)
    bundle = train_and_evaluate(
        df,
        algorithm="random_forest",
        source_dataset="unit_test_csv",
        is_simulated_baseline=False,
        min_rows=150,
    )

    ev = bundle.evaluation
    assert ev.dataset_rows == 180
    assert ev.accuracy >= 0.90
    assert ev.precision_weighted >= 0.90
    assert ev.recall_weighted >= 0.90
    assert ev.f1_weighted >= 0.90
    assert len(ev.confusion_matrix) == 3
    assert ev.labels == ["AMAN", "SIAGA", "BAHAYA"]

    model_path = tmp_path / "model.joblib"
    registry = ModelRegistry(model_path)
    assert registry.get_bundle() is None
    registry.set_bundle(bundle)
    assert model_path.exists()
    assert model_path.with_suffix(".metrics.json").exists()

    reloaded = ModelRegistry(model_path).get_bundle()
    assert reloaded is not None

    sample_bahaya = TelemetryPayload(
        jarak_cm=15.0,
        suhu=31.0,
        lembap=82.0,
        batas_bahaya=30,
        batas_siaga=45,
        status="BAHAYA",
        pompa=True,
        servo=90,
        buzzer=True,
        kamera=True,
        sensor_error=False,
        uptime_ms=1000,
    )
    pred = predict_telemetry(reloaded, sample_bahaya)
    assert pred is not None
    assert pred.predicted_label == "BAHAYA"
    assert 0.0 <= pred.confidence <= 1.0

    sample_error = TelemetryPayload(
        jarak_cm=999.0,
        suhu=None,
        lembap=None,
        batas_bahaya=30,
        batas_siaga=45,
        status="AMAN",
        pompa=False,
        servo=0,
        buzzer=False,
        kamera=False,
        sensor_error=True,
        uptime_ms=2000,
    )
    assert predict_telemetry(reloaded, sample_error) is None


def test_clean_rejects_small_dataset_or_missing_class() -> None:
    """Dataset kurang dari 150 baris atau kurang dari 3 kelas harus ditolak."""
    small_df = generate_baseline_demo_dataset(rows_per_class=20)
    with pytest.raises(DatasetValidationError):
        train_and_evaluate(small_df, min_rows=150)

    two_class_df = generate_baseline_demo_dataset(rows_per_class=80)
    two_class_df = two_class_df[two_class_df["label"] != "BAHAYA"]
    with pytest.raises(DatasetValidationError):
        train_and_evaluate(two_class_df, min_rows=150)
