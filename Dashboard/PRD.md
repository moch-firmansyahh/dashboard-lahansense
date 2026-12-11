# PRD: HYDROSHIELD DASHBOARD

## 1. Ringkasan

HYDROSHIELD adalah sistem pemantau ketinggian air berbasis ESP32. Dashboard ini menampilkan kondisi alat secara real-time, mencatat kejadian, dan (di fase lanjut) memungkinkan pengguna mengontrol alat dari jarak jauh.

## 2. Tujuan

- Menampilkan status air (AMAN, SIAGA, BAHAYA) secara real-time dengan jelas.
- Memberi peringatan visual saat kondisi berbahaya atau sensor bermasalah.
- Menyimpan dan menampilkan riwayat data untuk analisis.
- Memungkinkan kontrol manual pompa, servo, dan buzzer dengan aman.

## 3. Bukan Tujuan

- Tidak mengubah logika keputusan di firmware ESP32.
- Tidak ada sistem login multi-user pada versi ini.
- Tidak ada streaming video dari ESP32-CAM pada versi ini.

## 4. Pengguna

Operator atau anggota tim yang memantau kondisi air lewat laptop atau HP.

## 5. Perangkat Keras

ESP32, sensor ultrasonik HC-SR04, DHT11, potensiometer, relay (pompa), servo (pintu air), buzzer, 3 LED (hijau, kuning, merah), OLED SSD1306, dan ESP32-CAM.

## 6. Logika Status di Firmware (acuan, jangan diubah)

| Status | Syarat | Aksi alat |
|---|---|---|
| BAHAYA | jarak <= batas_bahaya | LED merah, pompa ON, servo 90, buzzer bunyi, kamera dipicu |
| SIAGA | jarak <= batas_siaga | LED kuning, pompa OFF, servo 45, buzzer mati |
| AMAN | selain itu | LED hijau, pompa OFF, servo 0, buzzer mati |
| REC MANUAL | tombol REC ditekan | kamera dipicu paksa |

- `batas_bahaya` dari potensiometer, rentang 10 sampai 100 cm.
- `batas_siaga = batas_bahaya + 15`.
- Jarak 999 berarti sensor timeout dan wajib diperlakukan sebagai **sensor error**.

## 7. Kebutuhan Fungsional

| ID | Kebutuhan | Fase |
|---|---|---|
| F1 | Menampilkan status koneksi broker dan status perangkat | 1 |
| F2 | Menampilkan status air dengan warna dan ikon | 1 |
| F3 | Menampilkan gauge level air, jarak, suhu, kelembapan, batas | 1 |
| F4 | Menampilkan status aktuator (pompa, servo, buzzer, kamera) | 1 |
| F5 | Banner peringatan saat BAHAYA atau sensor error | 1 |
| F6 | Deteksi data basi bila perangkat berhenti mengirim | 1 |
| F7 | Grafik jarak, suhu, dan kelembapan terhadap waktu | 2 |
| F8 | Log kejadian perubahan status dan ekspor CSV | 2 |
| F9 | Kontrol mode Auto/Manual, pompa, servo, buzzer | 3 |
| F10 | Mengubah batas bahaya dari dashboard | 3 |
| F11 | Penyimpanan riwayat permanen ke SQLite dan halaman Riwayat | 4 |

## 8. Kebutuhan Non-Fungsional

- Data tampil dengan latensi di bawah 2 detik dari publish.
- Aplikasi tidak crash saat payload rusak atau broker putus.
- Tidak ada koneksi MQTT ganda saat halaman refresh.
- Tampilan responsif dan semua teks berbahasa Indonesia.
- Tema dark dengan nuansa biru air.

## 9. Kriteria Sukses

- Dashboard menampilkan data dari simulator dan ESP32 asli tanpa perubahan kode.
- Perubahan status di alat muncul di dashboard dan tercatat di log.
- Perintah kontrol terbukti mengubah kondisi alat (dikonfirmasi lewat telemetry).
- `ruff` dan `pytest` lolos bersih.

## 10. Risiko dan Mitigasi

| Risiko | Mitigasi |
|---|---|
| Broker publik dipakai orang lain | Prefix topic unik dari `.env` |
| Sensor gagal dianggap aman | Jarak >= 999 diperlakukan sebagai sensor error |
| Streamlit rerun membuat koneksi ganda | `@st.cache_resource` untuk `MqttService` |
| Perintah manual berbahaya | Konfirmasi dialog dan nonaktif saat offline |
