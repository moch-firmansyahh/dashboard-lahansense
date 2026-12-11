"""Panel Asisten AI berbasis LLM (Opsional) dengan konteks sensor real-time."""

from __future__ import annotations

import streamlit as st

from hydroshield.config import Settings
from hydroshield.llm_assistant import ask_assistant, build_sensor_context
from hydroshield.models import PredictionResult, TelemetryPayload
from hydroshield.storage import HistoryStorage


def render_assistant_tab(
    *,
    settings: Settings,
    storage: HistoryStorage,
    telemetry: TelemetryPayload | None,
    prediction: PredictionResult | None,
) -> None:
    """Render tab interaksi bahasa alami AI Assistant."""
    st.subheader("💬 Asisten AI HYDROSHIELD (Opsional)")

    if settings.llm_provider == "gemini" and settings.gemini_api_key:
        st.success(f"Provider LLM aktif: **Google Gemini ({settings.gemini_model})**")
    elif settings.llm_provider == "ollama":
        st.info(
            f"Provider LLM aktif: **Ollama Lokal ({settings.ollama_model})** "
            f"di `{settings.ollama_base_url}`"
        )
    else:
        st.info(
            "Mode **Ringkasan Lokal** aktif (tanpa API key). "
            "Untuk mengaktifkan LLM penuh, isi `LLM_PROVIDER=gemini` dan `GEMINI_API_KEY` "
            "(atau `LLM_PROVIDER=ollama`) di `.env`."
        )

    history_df = storage.get_recent_telemetry(limit=60, minutes=15)

    with st.expander("Lihat Konteks Data Real yang Dikirim ke AI", expanded=False):
        st.code(
            build_sensor_context(
                telemetry=telemetry,
                prediction=prediction,
                tinggi_tandon_cm=settings.tinggi_tandon_cm,
                history_df=history_df,
            ),
            language="text",
        )

    if "ai_chat_history" not in st.session_state:
        st.session_state["ai_chat_history"] = []

    st.caption("Pertanyaan cepat:")
    q_cols = st.columns(3)
    quick_prompts = [
        "Mengapa sistem memprediksi status saat ini dan apa artinya?",
        "Apa rekomendasi tindakan keselamatan yang perlu dilakukan sekarang?",
        "Ringkas kondisi ketinggian air dan tren sensor 15 menit terakhir.",
    ]
    selected_prompt: str | None = None
    for idx, (col, prompt_text) in enumerate(zip(q_cols, quick_prompts, strict=True)):
        with col:
            if st.button(prompt_text, key=f"quick_ai_q_{idx}", width="stretch"):
                selected_prompt = prompt_text

    with st.form("ai_assistant_form", clear_on_submit=True):
        typed_prompt = st.text_input(
            "Tanyakan sesuatu tentang kondisi air, prediksi ML, atau aktuator:",
            placeholder="Contoh: Kenapa pompa menyala dan bagaimana tren level airnya?",
        )
        submitted = st.form_submit_button("Kirim Pertanyaan", type="primary")

    question_to_run = selected_prompt or (typed_prompt if submitted else None)
    if question_to_run:
        response = ask_assistant(
            question_to_run,
            settings=settings,
            telemetry=telemetry,
            prediction=prediction,
            history_df=history_df,
        )
        st.session_state["ai_chat_history"].append(
            {
                "question": question_to_run,
                "answer": response.answer,
                "provider": response.provider_used,
            }
        )

    for item in reversed(st.session_state["ai_chat_history"]):
        with st.container(border=True):
            st.markdown(f"**Anda:** {item['question']}")
            st.markdown(f"**Asisten AI** *({item['provider']})*: {item['answer']}")
