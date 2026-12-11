# HYDROSHIELD Dashboard (Stage 3 — IoT + Machine Learning + LLM Opsional)

Dashboard monitoring dan kontrol real-time untuk sistem pemantau ketinggian air **HYDROSHIELD** berbasis **Python + Streamlit** yang terhubung ke ESP32 melalui **MQTT**, dilengkapi penyimpanan **SQLite**, klasifikasi **Machine Learning (`scikit-learn`)**, serta **Asisten AI (LLM)** opsional sesuai `PRD.md`, `MQTT_CONTRACT.md`, dan `docs/Study Case Guideline Stage 3 - SIC 8 + LLM (1).pdf`.

## Fitur Lengkap yang Diimplementasikan

- **Fase 1 (F1–F6)**: Status koneksi broker & perangkat LWT, kartu status kondisi air (`AMAN`, `SIAGA`, `BAHAYA`, `REC MANUAL`), gauge level air, jarak, suhu, kelembapan, batas bahaya/siaga, status 4 aktuator, banner peringatan, dan deteksi data basi (`STALE_TIMEOUT_S`).
- **Fase 2 & 4 (F7, F8, F11)**: Penyimpanan riwayat permanen ke SQLite (`data/hydroshield.db`), grafik historis jarak/level/suhu/kelembapan, tabel log kejadian dengan filter, dan ekspor CSV.
- **Fase 3 (F9, F10)**: Kontrol jarak jauh mode `auto`/`manual`, pompa, servo (`0°`/`45°`/`90°`), buzzer, override `batas_bahaya` (`10..100` cm) dengan konfirmasi aman, serta **Kontrol Otomatis Berbasis Prediksi AI (`Sensor → Model ML → cmd Aktuator`)**.
- **Stage 3 Machine Learning (`scikit-learn`)**:
  - Perekam & ekspor dataset sensor berlabel (`>= 150` baris, `>= 3` kelas).
  - Pipeline training (`RandomForestClassifier`, `DecisionTreeClassifier`, `LogisticRegression`) lengkap dengan metrik **Accuracy, Precision, Recall, F1-Score**, dan **Confusion Matrix**.
  - Live prediction + confidence score di halaman utama.
- **Mode Simulasi Offline**: Dapat dijalankan dari sidebar tanpa broker MQTT maupun hardware ESP32.
- **Asisten AI (Opsional)**: Tanya-jawab bahasa alami dengan konteks sensor nyata (mendukung **Google Gemini API**, **Ollama lokal**, dan **Mode Ringkasan Lokal** tanpa API key).

## Struktur Proyek

```text
Dashboard/
├── app.py                        # Entrypoint Streamlit (4 tab + Mode Simulasi Offline)
├── pyproject.toml                # Konfigurasi proyek, pytest, dan ruff
├── .env.example                  # Template konfigurasi environment (tanpa secret)
├── .streamlit/config.toml        # Tema dark bernuansa biru air
├── scripts/
│   └── train_model.py            # CLI training & evaluasi model scikit-learn
├── simulator/
│   └── esp32_sim.py              # Simulator ESP32 (telemetry, status LWT, & subscriber cmd)
├── src/hydroshield/
│   ├── config.py                 # Pemuatan konfigurasi dari .env / environment
│   ├── models.py                 # Validasi payload telemetry, cmd, & kalkulasi level air
│   ├── mqtt_service.py           # Layanan MQTT thread-safe + publish cmd + AI auto-trigger
│   ├── storage.py                # Persistensi SQLite, event log, & ekspor CSV/dataset
│   ├── llm_assistant.py          # Integrasi Gemini/Ollama opsional + fallback lokal
│   ├── ml/
│   │   └── pipeline.py           # Cleaning, split, training, evaluasi, & inference ML
│   └── ui/
│       ├── theme.py              # CSS tema dark biru air
│       ├── components.py         # Panel monitoring, prediksi AI, & kontrol cmd
│       ├── charts.py             # Grafik historis & log kejadian
│       ├── ml_panel.py           # UI pengumpulan dataset, training, & confusion matrix
│       └── assistant_panel.py    # UI Asisten AI
└── tests/                        # Unit test lengkap
```

## Cara Menjalankan

### 1. Siapkan Konfigurasi `.env`

```powershell
Copy-Item .env.example .env
```

Sesuaikan `MQTT_TOPIC_PREFIX` dan `MQTT_DEVICE_ID` agar sama dengan firmware ESP32. Untuk mengaktifkan Gemini API pada tab **Asisten AI**, isi `LLM_PROVIDER=gemini` dan `GEMINI_API_KEY=...` di `.env` (jangan pernah menaruh API key di kode).

### 2. Jalankan Dashboard Streamlit

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### 3. Training Model ML Lewat CLI (Opsional, Bisa Juga Langsung dari Tab `Dataset & Model ML`)

```powershell
.\.venv\Scripts\python.exe scripts\train_model.py --data data\sensor_dataset.csv
```

Untuk bootstrap uji awal sebelum merekam data real:

```powershell
.\.venv\Scripts\python.exe scripts\train_model.py --bootstrap-demo
```

### 4. Simulator ESP32 (Jika Menguji Tanpa Hardware Asli)

```powershell
.\.venv\Scripts\python.exe simulator\esp32_sim.py --scenario cycle
```

### 5. Verifikasi Kode & Test

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\pytest.exe -v
```
