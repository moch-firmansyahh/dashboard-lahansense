# MQTT CONTRACT

Dokumen ini adalah satu-satunya sumber kebenaran untuk komunikasi antara ESP32, dashboard, dan simulator. Semua pihak wajib mengikuti persis.

## 1. Broker

- Host: `broker.hivemq.com`
- Port TCP: `1883`
- Broker bersifat publik, jadi prefix topic wajib unik.

## 2. Format Topic

`{PREFIX}/{DEVICE_ID}/{channel}`

Contoh: `hydroshield/firman-cci-2026/esp32-01/telemetry`

| Channel | Arah | QoS | Retained | Isi |
|---|---|---|---|---|
| `telemetry` | ESP32 ke dashboard | 0 | tidak | JSON data sensor dan status, tiap 1 detik |
| `status` | ESP32 ke dashboard | 1 | ya | teks `online` atau `offline` |
| `cmd` | dashboard ke ESP32 | 1 | tidak | JSON perintah kontrol |

`status` bernilai `online` saat ESP32 berhasil connect, dan `offline` dipublish otomatis oleh broker lewat **Last Will and Testament**.

## 3. Payload `telemetry`

Contoh (satu baris JSON):

`{"jarak_cm":42.5,"suhu":29.4,"lembap":71,"batas_bahaya":30,"batas_siaga":45,"status":"SIAGA","pompa":false,"servo":45,"buzzer":false,"kamera":false,"sensor_error":false,"uptime_ms":123456}`

| Field | Tipe | Keterangan |
|---|---|---|
| `jarak_cm` | float | Jarak sensor ke permukaan air. 999 berarti timeout |
| `suhu` | float atau null | Suhu DHT11 dalam Celsius, null jika error |
| `lembap` | float atau null | Kelembapan DHT11 dalam persen, null jika error |
| `batas_bahaya` | int | Batas bahaya aktif dalam cm |
| `batas_siaga` | int | Batas siaga aktif dalam cm |
| `status` | string | `AMAN`, `SIAGA`, `BAHAYA`, atau `REC MANUAL` |
| `pompa` | bool | True jika relay pompa menyala |
| `servo` | int | Posisi servo: 0, 45, atau 90 |
| `buzzer` | bool | True jika buzzer menyala |
| `kamera` | bool | True jika trigger kamera aktif |
| `sensor_error` | bool | True jika jarak timeout |
| `uptime_ms` | int | Waktu hidup ESP32 dalam milidetik |

## 4. Payload `cmd`

Semua field opsional, tetapi minimal satu harus ada. Contoh (satu baris JSON):

`{"mode":"manual","pompa":true,"servo":90,"buzzer":false}`

`{"mode":"auto"}`

`{"batas_bahaya":35}`

| Field | Tipe | Aturan |
|---|---|---|
| `mode` | string | `auto` atau `manual` |
| `pompa` | bool | Hanya dipakai saat mode manual |
| `servo` | int | Hanya 0, 45, atau 90 |
| `buzzer` | bool | Hanya dipakai saat mode manual |
| `batas_bahaya` | int | Rentang 10 sampai 100 |

Aturan perilaku ESP32:

- Pada mode `auto`, aktuator mengikuti logika status di firmware.
- Pada mode `manual`, aktuator mengikuti perintah terakhir sampai mode kembali `auto`.
- ESP32 mengonfirmasi perintah lewat nilai pada telemetry berikutnya.
- Jika `batas_bahaya` dikirim, override menggantikan nilai potensiometer sampai mode kembali `auto`.

## 5. Aturan Validasi di Dashboard

- Payload yang tidak lolos validasi dibuang dan dicatat lewat `logging`.
- `status` di luar daftar yang diizinkan dianggap payload tidak valid.
- Data dianggap basi jika tidak ada telemetry selama `STALE_TIMEOUT_S` detik.
- `level_air_persen = clamp((TINGGI_TANDON_CM - jarak_cm) / TINGGI_TANDON_CM * 100, 0, 100)`, dan tidak dihitung jika `sensor_error` true.
