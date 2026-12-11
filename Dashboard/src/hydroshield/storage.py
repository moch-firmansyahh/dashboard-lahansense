"""Penyimpanan riwayat telemetry, log kejadian, dan ekspor CSV berbasis SQLite."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from hydroshield.models import (
    PredictionResult,
    TelemetryPayload,
    calculate_water_level_percent,
)


class HistoryStorage:
    """Mengelola persistensi SQLite untuk grafik historis, log kejadian, dan dataset ML."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._last_recorded_status: str | None = None
        self._last_sensor_error: bool | None = None
        self._init_schema()

    @property
    def db_path(self) -> Path:
        """Lokasi file SQLite yang digunakan."""
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path, check_same_thread=False)

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recorded_at TEXT NOT NULL,
                    jarak_cm REAL NOT NULL,
                    level_air_persen REAL,
                    suhu REAL,
                    lembap REAL,
                    batas_bahaya INTEGER NOT NULL,
                    batas_siaga INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    predicted_label TEXT,
                    confidence REAL,
                    pompa INTEGER NOT NULL,
                    servo INTEGER NOT NULL,
                    buzzer INTEGER NOT NULL,
                    kamera INTEGER NOT NULL,
                    sensor_error INTEGER NOT NULL,
                    uptime_ms INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_telemetry_recorded_at
                ON telemetry_history (recorded_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS event_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recorded_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    previous_status TEXT,
                    new_status TEXT NOT NULL,
                    detail TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_recorded_at
                ON event_logs (recorded_at)
                """
            )
            row = conn.execute(
                "SELECT status, sensor_error FROM telemetry_history ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is not None:
                self._last_recorded_status = str(row[0])
                self._last_sensor_error = bool(row[1])

    def record_telemetry(
        self,
        telemetry: TelemetryPayload,
        *,
        tinggi_tandon_cm: float,
        prediction: PredictionResult | None = None,
        recorded_at: datetime | None = None,
    ) -> None:
        """Simpan satu titik telemetry dan catat event otomatis bila status berubah."""
        ts = (recorded_at or datetime.now().astimezone()).isoformat()
        level_pct = calculate_water_level_percent(telemetry, tinggi_tandon_cm)

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_history (
                    recorded_at, jarak_cm, level_air_persen, suhu, lembap,
                    batas_bahaya, batas_siaga, status, predicted_label, confidence,
                    pompa, servo, buzzer, kamera, sensor_error, uptime_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    telemetry.jarak_cm,
                    level_pct,
                    telemetry.suhu,
                    telemetry.lembap,
                    telemetry.batas_bahaya,
                    telemetry.batas_siaga,
                    telemetry.status,
                    prediction.predicted_label if prediction else None,
                    prediction.confidence if prediction else None,
                    int(telemetry.pompa),
                    telemetry.servo,
                    int(telemetry.buzzer),
                    int(telemetry.kamera),
                    int(telemetry.is_sensor_error),
                    telemetry.uptime_ms,
                ),
            )

            if (
                self._last_recorded_status is not None
                and telemetry.status != self._last_recorded_status
            ):
                detail = (
                    f"Perubahan status dari {self._last_recorded_status} ke {telemetry.status} "
                    f"(jarak={telemetry.jarak_cm:.1f} cm, batas_bahaya={telemetry.batas_bahaya} cm)"
                )
                conn.execute(
                    """
                    INSERT INTO event_logs (
                        recorded_at, event_type, previous_status, new_status, detail
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        ts,
                        "STATUS_CHANGE",
                        self._last_recorded_status,
                        telemetry.status,
                        detail,
                    ),
                )
            elif self._last_recorded_status is None:
                conn.execute(
                    """
                    INSERT INTO event_logs (
                        recorded_at, event_type, previous_status, new_status, detail
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        ts,
                        "STATUS_INIT",
                        None,
                        telemetry.status,
                        f"Status awal diterima: {telemetry.status} "
                        f"(jarak={telemetry.jarak_cm:.1f} cm)",
                    ),
                )

            if telemetry.is_sensor_error and not self._last_sensor_error:
                conn.execute(
                    """
                    INSERT INTO event_logs (
                        recorded_at, event_type, previous_status, new_status, detail
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        ts,
                        "SENSOR_ERROR",
                        self._last_recorded_status,
                        "SENSOR ERROR",
                        f"Sensor ultrasonik timeout (jarak={telemetry.jarak_cm:.1f} cm)",
                    ),
                )

            self._last_recorded_status = telemetry.status
            self._last_sensor_error = telemetry.is_sensor_error

    def record_event(
        self,
        *,
        event_type: str,
        new_status: str,
        detail: str,
        previous_status: str | None = None,
        recorded_at: datetime | None = None,
    ) -> None:
        """Catat kejadian manual (misalnya perintah kontrol atau aksi AI)."""
        ts = (recorded_at or datetime.now().astimezone()).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO event_logs (
                    recorded_at, event_type, previous_status, new_status, detail
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (ts, event_type, previous_status, new_status, detail),
            )

    def get_recent_telemetry(
        self,
        *,
        limit: int = 300,
        minutes: int | None = None,
    ) -> pd.DataFrame:
        """Ambil riwayat telemetry untuk grafik historis dan analisis."""
        query = (
            "SELECT recorded_at, jarak_cm, level_air_persen, suhu, lembap, "
            "batas_bahaya, batas_siaga, status, predicted_label, confidence, "
            "pompa, servo, buzzer, kamera, sensor_error, uptime_ms "
            "FROM telemetry_history"
        )
        params: list[object] = []
        if minutes is not None and minutes > 0:
            cutoff = (datetime.now().astimezone() - timedelta(minutes=minutes)).isoformat()
            query += " WHERE recorded_at >= ?"
            params.append(cutoff)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            df = pd.read_sql_query(query, conn, params=params)

        if df.empty:
            return df
        df["recorded_at"] = pd.to_datetime(df["recorded_at"], format="ISO8601")
        return df.sort_values("recorded_at").reset_index(drop=True)

    def get_event_logs(
        self,
        *,
        limit: int = 200,
        status_filter: str | None = None,
    ) -> pd.DataFrame:
        """Ambil daftar log kejadian terbaru."""
        query = (
            "SELECT id, recorded_at, event_type, previous_status, new_status, detail "
            "FROM event_logs"
        )
        params: list[object] = []
        if status_filter and status_filter != "SEMUA":
            query += " WHERE new_status = ?"
            params.append(status_filter)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_total_telemetry_count(self) -> int:
        """Hitung total baris telemetry yang tersimpan di database."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM telemetry_history").fetchone()
            return int(row[0]) if row else 0

    def export_events_csv(self, *, limit: int = 1000) -> bytes:
        """Ekspor log kejadian sebagai CSV UTF-8."""
        df = self.get_event_logs(limit=limit)
        return df.to_csv(index=False).encode("utf-8")

    def export_ml_dataset_dataframe(self) -> pd.DataFrame:
        """Ambil baris telemetry valid yang siap dijadikan dataset training ML (3 kelas)."""
        query = (
            "SELECT jarak_cm, suhu, lembap, batas_bahaya, batas_siaga, status AS label "
            "FROM telemetry_history "
            "WHERE sensor_error = 0 AND status IN ('AMAN', 'SIAGA', 'BAHAYA') "
            "ORDER BY id ASC"
        )
        with self._lock, self._connect() as conn:
            return pd.read_sql_query(query, conn)

    def export_ml_dataset_csv(self) -> tuple[bytes, int, dict[str, int]]:
        """Ekspor dataset berlabel untuk ML beserta jumlah total baris dan distribusi kelas."""
        df = self.export_ml_dataset_dataframe()
        counts = (
            {str(k): int(v) for k, v in df["label"].value_counts().items()} if not df.empty else {}
        )
        return df.to_csv(index=False).encode("utf-8"), int(len(df)), counts
