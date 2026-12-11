#include "esp_camera.h"
#include "FS.h"
#include "SD_MMC.h"
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"

// Definisi Pin AI-Thinker ESP32-CAM
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// Pin Trigger dari ESP32 Utama (D19 -> IO16) & LED Flash
#define TRIGGER_PIN       16
#define FLASH_LED_PIN      4

int photoCount = 1;
bool lastTriggerState = LOW;

void setup() {
  // Matikan brownout detector internal agar tidak mudah restart saat flash/capture
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);

  Serial.begin(115200);
  delay(1000);
  Serial.println("\n=== Memulai Sistem HydroShield CAM ===");

  pinMode(TRIGGER_PIN, INPUT_PULLDOWN);
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  // Konfigurasi Kamera OV2640 (Anti cam_dma_config failed)
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;

  // Pengaturan Frame Buffer Aman (Mengatasi error 0xffffffff / PSRAM)
  config.frame_size   = FRAMESIZE_VGA;       // Resolusi 640x480 stabil & ringan
  config.jpeg_quality = 12;                  // Kualitas JPEG (10-12 bagus & cepat)
  config.fb_count     = 1;                   // Gunakan 1 frame buffer saja
  config.fb_location  = CAMERA_FB_IN_DRAM;   // Alokasi di DRAM agar tidak gagal jika PSRAM bermasalah
  config.grab_mode    = CAMERA_GRAB_WHEN_EMPTY;

  // Inisialisasi Kamera
  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Inisialisasi Kamera Gagal! Kode Error: 0x%x\n", err);
    return;
  }
  Serial.println("Kamera OV2640 Siap!");

  // Inisialisasi MicroSD Mode 1-Bit (true = 1-bit mode, bebas bentrok dengan IO4/Flash)
  if (!SD_MMC.begin("/sdcard", true)) {
    Serial.println("SD Card Mount Failed! Pastikan format FAT32.");
    return;
  }

  uint8_t cardType = SD_MMC.cardType();
  if (cardType == CARD_NONE) {
    Serial.println("Tidak ada kartu MicroSD terpasang!");
    return;
  }

  // Cari nomor urut foto terakhir agar file lama tidak tertimpa
  while (SD_MMC.exists("/foto_" + String(photoCount) + ".jpg")) {
    photoCount++;
  }

  Serial.println("SD Card Siap! Menunggu sinyal BAHAYA / REC di IO16...");
}

void takeAndSavePhoto() {
  Serial.println("Sinyal Bahaya/REC diterima! Memotret...");

  // Nyalakan flash sebentar untuk pencahayaan
  digitalWrite(FLASH_LED_PIN, HIGH);
  delay(150);

  camera_fb_t * fb = esp_camera_fb_get();
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!fb) {
    Serial.println("Gagal mengambil gambar (Frame Buffer NULL)");
    return;
  }

  String path = "/foto_" + String(photoCount) + ".jpg";
  fs::FS &fs = SD_MMC;
  File file = fs.open(path.c_str(), FILE_WRITE);

  if (!file) {
    Serial.println("Gagal membuka file di MicroSD untuk menulis!");
  } else {
    file.write(fb->buf, fb->len);
    Serial.printf("Foto tersimpan: %s (Ukuran: %u bytes)\n", path.c_str(), fb->len);
    photoCount++;
  }

  file.close();
  esp_camera_fb_return(fb);
}

void loop() {
  bool currentTriggerState = digitalRead(TRIGGER_PIN);

  // Memotret saat sinyal berubah dari LOW ke HIGH (rising edge)
  if (currentTriggerState == HIGH && lastTriggerState == LOW) {
    delay(50); // Debounce sinyal
    if (digitalRead(TRIGGER_PIN) == HIGH) {
      takeAndSavePhoto();
    }
  }

  lastTriggerState = currentTriggerState;
  delay(20);
}