"""Konstanta visual dan CSS tema dark bernuansa biru air untuk HYDROSHIELD."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StatusStyle:
    """Gaya visual untuk setiap status air atau kondisi khusus."""

    label: str
    icon: str
    color: str
    bg_color: str
    border_color: str
    description: str


STATUS_STYLES: dict[str, StatusStyle] = {
    "AMAN": StatusStyle(
        label="AMAN",
        icon="🛡️",
        color="#34D399",
        bg_color="linear-gradient(135deg, rgba(16, 185, 129, 0.16), rgba(12, 33, 54, 0.92))",
        border_color="rgba(52, 211, 153, 0.50)",
        description="Ketinggian air berada dalam batas normal.",
    ),
    "SIAGA": StatusStyle(
        label="SIAGA",
        icon="⚠️",
        color="#FBBF24",
        bg_color="linear-gradient(135deg, rgba(245, 158, 11, 0.18), rgba(12, 33, 54, 0.92))",
        border_color="rgba(251, 191, 36, 0.55)",
        description="Ketinggian air mendekati batas bahaya. Pantau secara berkala.",
    ),
    "BAHAYA": StatusStyle(
        label="BAHAYA",
        icon="🚨",
        color="#F87171",
        bg_color="linear-gradient(135deg, rgba(239, 68, 68, 0.22), rgba(12, 33, 54, 0.92))",
        border_color="rgba(248, 113, 113, 0.72)",
        description="Ketinggian air melewati batas bahaya! Pompa dan peringatan aktif.",
    ),
    "REC MANUAL": StatusStyle(
        label="REC MANUAL",
        icon="📸",
        color="#38BDF8",
        bg_color="linear-gradient(135deg, rgba(14, 165, 233, 0.20), rgba(12, 33, 54, 0.92))",
        border_color="rgba(56, 189, 248, 0.60)",
        description="Pemicu perekaman kamera manual sedang aktif.",
    ),
}

SENSOR_ERROR_STYLE = StatusStyle(
    label="SENSOR ERROR",
    icon="🔧",
    color="#FB923C",
    bg_color="linear-gradient(135deg, rgba(249, 115, 22, 0.20), rgba(12, 33, 54, 0.92))",
    border_color="rgba(251, 146, 60, 0.65)",
    description="Pembacaan sensor jarak timeout (>= 999 cm) atau bermasalah.",
)

UNKNOWN_STATUS_STYLE = StatusStyle(
    label="MENUNGGU DATA",
    icon="📡",
    color="#94A3B8",
    bg_color="linear-gradient(135deg, rgba(56, 189, 248, 0.08), rgba(12, 33, 54, 0.92))",
    border_color="rgba(56, 189, 248, 0.28)",
    description="Belum ada data telemetry yang diterima dari perangkat.",
)


def get_status_style(status: str | None, *, is_sensor_error: bool = False) -> StatusStyle:
    """Ambil gaya visual untuk status air; prioritaskan indikator error jika sensor timeout."""
    if is_sensor_error:
        return SENSOR_ERROR_STYLE
    if status and status in STATUS_STYLES:
        return STATUS_STYLES[status]
    return UNKNOWN_STATUS_STYLE


CUSTOM_CSS = """
<style>
    .stApp {
        background: radial-gradient(circle at 85% 0%, #0E345A 0%, #06121E 48%, #040B13 100%);
        color: #E6F4FA;
    }

    .block-container {
        max-width: 1240px;
        padding-top: 1.4rem;
        padding-bottom: 2.2rem;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    .hs-topbar {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 0.75rem 1.25rem;
        padding-bottom: 0.85rem;
        margin-bottom: 0.85rem;
        border-bottom: 1px solid rgba(56, 189, 248, 0.20);
    }

    .hs-brand {
        display: flex;
        align-items: center;
        gap: 0.75rem;
    }

    .hs-logo-badge {
        width: 44px;
        height: 44px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.45rem;
        background: linear-gradient(135deg, rgba(14, 165, 233, 0.28), rgba(6, 78, 122, 0.45));
        border: 1px solid rgba(56, 189, 248, 0.45);
    }

    .hs-title {
        font-size: 1.45rem;
        font-weight: 800;
        letter-spacing: 0.04em;
        color: #F0F9FF;
        line-height: 1.15;
        margin: 0;
    }

    .hs-subtitle {
        font-size: 0.86rem;
        color: #93C5FD;
        margin-top: 0.15rem;
    }

    .hs-topic-chip {
        background: rgba(12, 33, 54, 0.9);
        border: 1px solid rgba(56, 189, 248, 0.24);
        border-radius: 10px;
        padding: 0.45rem 0.8rem;
        font-size: 0.8rem;
        color: #BAE6FD;
    }

    .hs-topic-chip code {
        color: #38BDF8;
        background: transparent;
        padding: 0;
    }

    .hs-status-strip {
        background: rgba(12, 33, 54, 0.72);
        border: 1px solid rgba(56, 189, 248, 0.18);
        border-radius: 12px;
        padding: 0.65rem 0.9rem;
        margin-bottom: 0.9rem;
    }

    .hs-badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.55rem;
        align-items: center;
    }

    .hs-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        padding: 0.34rem 0.78rem;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
        border: 1px solid transparent;
    }

    .hs-pill-ok {
        background: rgba(16, 185, 129, 0.15);
        border-color: rgba(52, 211, 153, 0.42);
        color: #6EE7B7;
    }

    .hs-pill-warn {
        background: rgba(245, 158, 11, 0.15);
        border-color: rgba(251, 191, 36, 0.45);
        color: #FCD34D;
    }

    .hs-pill-err {
        background: rgba(239, 68, 68, 0.17);
        border-color: rgba(248, 113, 113, 0.50);
        color: #FCA5A5;
    }

    .hs-pill-info {
        background: rgba(14, 165, 233, 0.15);
        border-color: rgba(56, 189, 248, 0.42);
        color: #7DD3FC;
    }

    .hs-status-hero {
        border-radius: 14px;
        padding: 1.15rem 1.4rem;
        border: 1.5px solid;
        margin-bottom: 1.15rem;
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 1rem;
    }

    .hs-hero-eyebrow {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.09em;
        color: #93C5FD;
        font-weight: 600;
    }

    .hs-status-label {
        font-size: 1.9rem;
        font-weight: 800;
        letter-spacing: 0.03em;
        line-height: 1.15;
        margin: 0.2rem 0 0.3rem 0;
    }

    .hs-hero-desc {
        font-size: 0.93rem;
        color: #E2E8F0;
    }

    .hs-hero-meta {
        display: flex;
        gap: 0.65rem;
        flex-wrap: wrap;
    }

    .hs-mini-stat {
        background: rgba(6, 18, 30, 0.55);
        border: 1px solid rgba(56, 189, 248, 0.22);
        border-radius: 10px;
        padding: 0.55rem 0.9rem;
        min-width: 118px;
    }

    .hs-mini-label {
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #94A3B8;
    }

    .hs-mini-value {
        font-size: 1.02rem;
        font-weight: 700;
        color: #E0F2FE;
        margin-top: 0.12rem;
    }

    .hs-section-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #BAE6FD;
        letter-spacing: 0.02em;
        margin: 0.4rem 0 0.65rem 0;
    }

    .hs-panel {
        background: rgba(12, 33, 54, 0.84);
        border: 1px solid rgba(56, 189, 248, 0.22);
        border-radius: 14px;
        padding: 0.95rem 1.05rem;
    }

    .hs-kpi-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.75rem;
    }

    @media (max-width: 900px) {
        .hs-kpi-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
    }

    @media (max-width: 520px) {
        .hs-kpi-grid {
            grid-template-columns: 1fr;
        }
    }

    .hs-kpi-card {
        background: rgba(12, 33, 54, 0.86);
        border: 1px solid rgba(56, 189, 248, 0.22);
        border-radius: 12px;
        padding: 0.95rem 1rem;
        min-height: 116px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    .hs-kpi-card-warn {
        border-color: rgba(251, 146, 60, 0.55);
        background: rgba(249, 115, 22, 0.08);
    }

    .hs-kpi-label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #93C5FD;
        font-weight: 600;
    }

    .hs-kpi-value {
        font-size: 1.6rem;
        font-weight: 800;
        color: #F0F9FF;
        line-height: 1.15;
        margin: 0.25rem 0;
    }

    .hs-kpi-hint {
        font-size: 0.78rem;
        color: #94A3B8;
    }

    .hs-actuator-card {
        background: rgba(12, 33, 54, 0.86);
        border: 1px solid rgba(56, 189, 248, 0.20);
        border-radius: 12px;
        padding: 0.95rem 1rem;
        min-height: 108px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    .hs-actuator-active {
        background: linear-gradient(135deg, rgba(14, 165, 233, 0.16), rgba(12, 33, 54, 0.92));
        border-color: rgba(56, 189, 248, 0.55);
    }

    .hs-actuator-danger {
        background: linear-gradient(135deg, rgba(239, 68, 68, 0.18), rgba(12, 33, 54, 0.92));
        border-color: rgba(248, 113, 113, 0.60);
    }

    .hs-actuator-title {
        font-size: 0.78rem;
        color: #93C5FD;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        font-weight: 600;
    }

    .hs-actuator-state {
        font-size: 1.2rem;
        font-weight: 800;
        margin: 0.25rem 0;
    }

    .hs-actuator-sub {
        font-size: 0.78rem;
        color: #94A3B8;
    }
</style>
"""
