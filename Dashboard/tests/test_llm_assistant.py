"""Unit test untuk modul AI Assistant opsional dengan mock HTTP client."""

from __future__ import annotations

import httpx
import pandas as pd
import pytest

from hydroshield.config import load_settings
from hydroshield.llm_assistant import ask_assistant, build_sensor_context
from hydroshield.models import PredictionResult, TelemetryPayload


def _sample_telemetry() -> TelemetryPayload:
    return TelemetryPayload(
        jarak_cm=25.0,
        suhu=30.2,
        lembap=78.0,
        batas_bahaya=30,
        batas_siaga=45,
        status="BAHAYA",
        pompa=True,
        servo=90,
        buzzer=True,
        kamera=True,
        sensor_error=False,
        uptime_ms=5000,
    )


def test_build_context_and_local_fallback_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tanpa API key, asisten tetap merespons memakai data sensor faktual."""
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings(load_env_file=False)

    pred = PredictionResult(
        predicted_label="BAHAYA",
        confidence=0.96,
        probabilities={"AMAN": 0.01, "SIAGA": 0.03, "BAHAYA": 0.96},
        model_name="RandomForestClassifier",
        source_dataset="test",
    )
    hist = pd.DataFrame({"jarak_cm": [40.0, 32.0, 25.0]})
    ctx = build_sensor_context(
        telemetry=_sample_telemetry(),
        prediction=pred,
        tinggi_tandon_cm=120.0,
        history_df=hist,
    )
    assert "25.0 cm" in ctx
    assert "96.0%" in ctx

    resp = ask_assistant(
        "Kenapa status bahaya?",
        settings=settings,
        telemetry=_sample_telemetry(),
        prediction=pred,
        history_df=hist,
    )
    assert resp.provider_used == "ringkasan_lokal"
    assert "25.0 cm" in resp.answer
    assert "96.0%" in resp.answer


def test_gemini_provider_with_mock_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provider Gemini mengirim x-goog-api-key di header dan mengembalikan jawaban LLM."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    settings = load_settings(load_env_file=False)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "test-key-123"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "Status BAHAYA karena jarak 25.0 cm."}]}}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resp = ask_assistant(
        "Jelaskan kondisi sekarang",
        settings=settings,
        telemetry=_sample_telemetry(),
        prediction=None,
        http_client=client,
    )
    assert "Gemini" in resp.provider_used
    assert "25.0 cm" in resp.answer


def test_vertex_express_key_routes_to_aiplatform(monkeypatch: pytest.MonkeyPatch) -> None:
    """API key berawalan AQ. otomatis memakai endpoint Vertex AI Express."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.FakeExpressKey")
    settings = load_settings(load_env_file=False)

    def handler(request: httpx.Request) -> httpx.Response:
        assert "aiplatform.googleapis.com" in str(request.url)
        assert request.headers.get("x-goog-api-key") == "AQ.FakeExpressKey"
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "OK dari Vertex Express."}]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resp = ask_assistant(
        "Cek status",
        settings=settings,
        telemetry=_sample_telemetry(),
        prediction=None,
        http_client=client,
    )
    assert "Gemini" in resp.provider_used
    assert "Vertex Express" in resp.answer
