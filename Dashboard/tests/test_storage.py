"""Unit test untuk penyimpanan riwayat SQLite, log kejadian, dan ekspor CSV."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from hydroshield.models import PredictionResult, TelemetryPayload
from hydroshield.storage import HistoryStorage


def _make_telemetry(
    *,
    jarak_cm: float = 60.0,
    status: str = "AMAN",
    sensor_error: bool = False,
) -> TelemetryPayload:
    return TelemetryPayload(
        jarak_cm=jarak_cm,
        suhu=28.5,
        lembap=70.0,
        batas_bahaya=30,
        batas_siaga=45,
        status=status,
        pompa=(status == "BAHAYA"),
        servo=90 if status == "BAHAYA" else (45 if status == "SIAGA" else 0),
        buzzer=(status == "BAHAYA"),
        kamera=(status == "BAHAYA"),
        sensor_error=sensor_error,
        uptime_ms=10_000,
    )


def test_storage_records_telemetry_status_transitions_and_exports_csv(tmp_path: Path) -> None:
    """Perubahan status dan sensor error harus tercatat otomatis di SQLite dan CSV."""
    db_file = tmp_path / "test_hydroshield.db"
    storage = HistoryStorage(db_file)
    base_time = datetime.now().astimezone()

    pred_aman = PredictionResult(
        predicted_label="AMAN",
        confidence=0.95,
        probabilities={"AMAN": 0.95, "SIAGA": 0.04, "BAHAYA": 0.01},
        model_name="RandomForestClassifier",
        source_dataset="test",
    )

    storage.record_telemetry(
        _make_telemetry(jarak_cm=80.0, status="AMAN"),
        tinggi_tandon_cm=120.0,
        prediction=pred_aman,
        recorded_at=base_time - timedelta(seconds=20),
    )
    storage.record_telemetry(
        _make_telemetry(jarak_cm=38.0, status="SIAGA"),
        tinggi_tandon_cm=120.0,
        recorded_at=base_time - timedelta(seconds=10),
    )
    storage.record_telemetry(
        _make_telemetry(jarak_cm=999.0, status="AMAN", sensor_error=True),
        tinggi_tandon_cm=120.0,
        recorded_at=base_time,
    )

    assert storage.get_total_telemetry_count() == 3

    hist_df = storage.get_recent_telemetry(limit=10, minutes=5)
    assert len(hist_df) == 3
    assert hist_df.iloc[0]["predicted_label"] == "AMAN"

    events_df = storage.get_event_logs(limit=20)
    event_types = set(events_df["event_type"].tolist())
    assert "STATUS_INIT" in event_types
    assert "STATUS_CHANGE" in event_types
    assert "SENSOR_ERROR" in event_types

    csv_bytes = storage.export_events_csv()
    assert b"STATUS_CHANGE" in csv_bytes

    ds_bytes, valid_rows, counts = storage.export_ml_dataset_csv()
    assert valid_rows == 2  # baris sensor_error=1 dikecualikan dari dataset ML
    assert counts == {"AMAN": 1, "SIAGA": 1}
    assert b"jarak_cm,suhu,lembap,batas_bahaya,batas_siaga,label" in ds_bytes
