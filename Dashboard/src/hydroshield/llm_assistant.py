"""Asisten AI opsional berbasis LLM (Gemini API / Ollama) dengan konteks sensor nyata."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
import pandas as pd

from hydroshield.config import Settings
from hydroshield.models import (
    PredictionResult,
    TelemetryPayload,
    calculate_water_level_percent,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Kamu adalah Asisten AI untuk sistem pemantau ketinggian air HYDROSHIELD. "
    "Jawab selalu dalam Bahasa Indonesia yang ringkas, jelas, dan akurat. "
    "ATURAN KETAT: Gunakan HANYA angka sensor, status, confidence score, dan ringkasan "
    "historis yang ada pada KONTEKS DATA di bawah. JANGAN pernah mengarang nilai sensor, "
    "confidence score, atau hasil prediksi. Jika suatu data tidak tersedia (None/belum ada), "
    "nyatakan dengan jujur bahwa data tersebut belum tersedia. Ingatkan bahwa rekomendasi AI "
    "adalah saran pendukung dan bukan pengganti sistem keselamatan utama."
)


@dataclass(frozen=True)
class AssistantResponse:
    """Respons dari AI Assistant beserta sumbernya."""

    answer: str
    provider_used: str
    error: str | None = None


def build_sensor_context(
    *,
    telemetry: TelemetryPayload | None,
    prediction: PredictionResult | None,
    tinggi_tandon_cm: float,
    history_df: pd.DataFrame | None = None,
) -> str:
    """Bangun konteks faktual dari sensor, prediksi ML, dan ringkasan historis."""
    lines: list[str] = ["=== KONTEKS DATA HYDROSHIELD ==="]

    if telemetry is None:
        lines.append("Data telemetry terbaru: TIDAK TERSEDIA (belum ada data dari perangkat).")
    else:
        level_pct = calculate_water_level_percent(telemetry, tinggi_tandon_cm)
        level_text = f"{level_pct:.1f}%" if level_pct is not None else "TIDAK TERSEDIA"
        suhu_text = f"{telemetry.suhu:.1f} C" if telemetry.suhu is not None else "ERROR/NULL"
        lembap_text = f"{telemetry.lembap:.0f}%" if telemetry.lembap is not None else "ERROR/NULL"
        lines.extend(
            [
                f"- Status firmware/terkini: {telemetry.status}",
                f"- Jarak ke air: {telemetry.jarak_cm:.1f} cm",
                f"- Level air: {level_text}",
                f"- Tinggi tandon acuan: {tinggi_tandon_cm:.0f} cm",
                f"- Suhu: {suhu_text}",
                f"- Kelembapan: {lembap_text}",
                f"- Batas bahaya: <= {telemetry.batas_bahaya} cm",
                f"- Batas siaga: <= {telemetry.batas_siaga} cm",
                f"- Sensor error ultrasonik: {'YA' if telemetry.is_sensor_error else 'TIDAK'}",
                (
                    f"- Aktuator: pompa={'MENYALA' if telemetry.pompa else 'MATI'}, "
                    f"servo={telemetry.servo} derajat, "
                    f"buzzer={'BUNYI' if telemetry.buzzer else 'MATI'}, "
                    f"kamera={'AKTIF' if telemetry.kamera else 'STANDBY'}"
                ),
            ]
        )

    if prediction is None:
        lines.append("Hasil prediksi model ML: TIDAK TERSEDIA.")
    else:
        probs_str = ", ".join(
            f"{label}: {prob * 100:.1f}%"
            for label, prob in sorted(prediction.probabilities.items())
        )
        lines.extend(
            [
                f"- Model ML aktif: {prediction.model_name} (sumber: {prediction.source_dataset})",
                f"- Label prediksi ML: {prediction.predicted_label}",
                f"- Confidence score: {prediction.confidence * 100:.1f}%",
                f"- Distribusi probabilitas: {probs_str}",
            ]
        )

    if history_df is not None and not history_df.empty:
        valid_dist = history_df["jarak_cm"].dropna()
        lines.append(
            f"- Ringkasan historis ({len(history_df)} sampel terakhir): "
            f"jarak min={valid_dist.min():.1f} cm, "
            f"jarak maks={valid_dist.max():.1f} cm, "
            f"rata-rata={valid_dist.mean():.1f} cm"
        )
    else:
        lines.append("- Ringkasan historis: BELUM ADA DATA.")

    return "\n".join(lines)


def _local_context_summary(
    *,
    telemetry: TelemetryPayload | None,
    prediction: PredictionResult | None,
    tinggi_tandon_cm: float,
) -> str:
    if telemetry is None:
        return (
            "Belum ada data telemetry yang masuk dari ESP32 maupun mode simulasi, "
            "sehingga kondisi air dan rekomendasi belum dapat dianalisis."
        )

    if telemetry.is_sensor_error:
        return (
            f"Sensor ultrasonik melaporkan kondisi ERROR/timeout "
            f"(jarak={telemetry.jarak_cm:.1f} cm). "
            "Level air tidak dapat dihitung. Rekomendasi: periksa kabel TRIG/ECHO, "
            "pembagi tegangan, dan pasokan daya sensor HC-SR04 sebelum menganggap kondisi aman."
        )

    level_pct = calculate_water_level_percent(telemetry, tinggi_tandon_cm)
    level_str = f"{level_pct:.1f}%" if level_pct is not None else "tidak tersedia"
    pred_str = (
        f"Model ML ({prediction.model_name}) memprediksi **{prediction.predicted_label}** "
        f"dengan tingkat keyakinan **{prediction.confidence * 100:.1f}%**."
        if prediction is not None
        else "Prediksi model ML belum tersedia."
    )

    if telemetry.status == "BAHAYA" or (
        prediction is not None and prediction.predicted_label == "BAHAYA"
    ):
        saran = (
            "Pastikan pompa air aktif, pintu air (servo) terbuka penuh 90°, "
            "dan lakukan pemeriksaan lapangan segera."
        )
    elif telemetry.status == "SIAGA" or (
        prediction is not None and prediction.predicted_label == "SIAGA"
    ):
        saran = (
            "Pantau tren kenaikan air di grafik historis secara berkala dan pastikan "
            "pintu air serta pompa siap bekerja."
        )
    else:
        saran = "Kondisi masih terkendali; lanjutkan pemantauan rutin."

    return (
        f"Pembacaan saat ini: jarak permukaan air **{telemetry.jarak_cm:.1f} cm** "
        f"(level terisi **{level_str}**) dengan batas siaga <= {telemetry.batas_siaga} cm "
        f"dan batas bahaya <= {telemetry.batas_bahaya} cm. {pred_str} "
        f"Saran: {saran} *(Catatan: rekomendasi AI bersifat pendukung, bukan pengganti "
        "keputusan keselamatan utama.)*"
    )


def ask_assistant(
    question: str,
    *,
    settings: Settings,
    telemetry: TelemetryPayload | None,
    prediction: PredictionResult | None,
    history_df: pd.DataFrame | None = None,
    http_client: httpx.Client | None = None,
) -> AssistantResponse:
    """Kirim pertanyaan pengguna ke LLM (Gemini/Ollama) atau fallback ringkasan lokal."""
    cleaned_question = question.strip()
    if not cleaned_question:
        return AssistantResponse(
            answer="Silakan masukkan pertanyaan terlebih dahulu.",
            provider_used="validation",
        )

    context = build_sensor_context(
        telemetry=telemetry,
        prediction=prediction,
        tinggi_tandon_cm=settings.tinggi_tandon_cm,
        history_df=history_df,
    )
    user_prompt = f"{context}\n\nPertanyaan pengguna: {cleaned_question}"

    provider = settings.llm_provider.lower()
    if provider == "gemini" and settings.gemini_api_key:
        try:
            answer = _query_gemini(
                user_prompt,
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                http_client=http_client,
            )
            return AssistantResponse(
                answer=answer, provider_used=f"Gemini ({settings.gemini_model})"
            )
        except Exception as exc:
            logger.warning("Gagal menghubungi Gemini API: %s", exc)
            fallback = _local_context_summary(
                telemetry=telemetry,
                prediction=prediction,
                tinggi_tandon_cm=settings.tinggi_tandon_cm,
            )
            return AssistantResponse(
                answer=(
                    f"{fallback}\n\n"
                    "_(Mode fallback lokal aktif karena Gemini API gagal dihubungi.)_"
                ),
                provider_used="fallback_lokal",
                error=str(exc),
            )

    if provider == "ollama":
        try:
            answer = _query_ollama(
                user_prompt,
                base_url=settings.ollama_base_url,
                model=settings.ollama_model,
                http_client=http_client,
            )
            return AssistantResponse(
                answer=answer, provider_used=f"Ollama ({settings.ollama_model})"
            )
        except Exception as exc:
            logger.warning("Gagal menghubungi Ollama: %s", exc)
            fallback = _local_context_summary(
                telemetry=telemetry,
                prediction=prediction,
                tinggi_tandon_cm=settings.tinggi_tandon_cm,
            )
            return AssistantResponse(
                answer=(
                    f"{fallback}\n\n"
                    "_(Mode fallback lokal aktif karena Ollama tidak aktif/terjangkau.)_"
                ),
                provider_used="fallback_lokal",
                error=str(exc),
            )

    fallback = _local_context_summary(
        telemetry=telemetry,
        prediction=prediction,
        tinggi_tandon_cm=settings.tinggi_tandon_cm,
    )
    return AssistantResponse(
        answer=(
            f"{fallback}\n\n"
            "_(Mode ringkasan lokal aktif. Atur `LLM_PROVIDER=gemini` + `GEMINI_API_KEY` "
            "atau `LLM_PROVIDER=ollama` di `.env` untuk memakai LLM penuh.)_"
        ),
        provider_used="ringkasan_lokal",
    )


def _query_gemini(
    user_prompt: str,
    *,
    api_key: str,
    model: str,
    http_client: httpx.Client | None = None,
) -> str:
    if api_key.startswith("AQ."):
        url = (
            f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
        )
    else:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 500},
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    if http_client is not None:
        resp = http_client.post(url, json=body, headers=headers, timeout=15.0)
    else:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, json=body, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Respons Gemini tidak memiliki kandidat jawaban")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(str(p.get("text", "")) for p in parts).strip()
    if not text:
        raise RuntimeError("Respons Gemini kosong")
    return text


def _query_ollama(
    user_prompt: str,
    *,
    base_url: str,
    model: str,
    http_client: httpx.Client | None = None,
) -> str:
    url = f"{base_url.rstrip('/')}/api/chat"
    body = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    if http_client is not None:
        resp = http_client.post(url, json=body, timeout=20.0)
    else:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(url, json=body, timeout=20.0)
    resp.raise_for_status()
    data = resp.json()
    text = str(data.get("message", {}).get("content", "")).strip()
    if not text:
        raise RuntimeError("Respons Ollama kosong")
    return text
