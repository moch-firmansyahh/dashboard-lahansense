#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <DHT.h>
#include <ESP32Servo.h>

// --- KONFIGURASI LAYAR OLED 0.96" (128x64) ---
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);

// --- KONFIGURASI SENSOR DHT11 ---
#define DHTPIN 15       // D15
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// --- DEFINISI PIN SESUAI WIRING FISIK ---
#define TRIG_PIN 5      // D5
#define ECHO_PIN 18     // D18 (lewat pembagi tegangan 1k & 2k)
#define POT_PIN 34      // D34 (ADC)
#define BTN_REC_PIN 32  // D32 (Pushbutton REC)

#define RELAY_PIN 26    // D26 (IN1 Relay 2-Channel)
#define SERVO_PIN 13    // D13 (PWM Servo)
#define BUZZER_PIN 25   // D25 (Piezo Buzzer)

#define LED_HIJAU 14    // D14
#define LED_KUNING 27   // D27
#define LED_MERAH 33    // D33

#define CAM_TRIG_PIN 19 // D19 -> terhubung ke IO16 ESP32-CAM

Servo pintuAir;

// Logika Relay (Kebanyakan modul relay 2-channel bersifat Active LOW)
#define RELAY_ON LOW
#define RELAY_OFF HIGH

void setup() {
  Serial.begin(115200);

  // Inisialisasi Pin Input
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(BTN_REC_PIN, INPUT_PULLUP);

  // Inisialisasi Pin Output
  pinMode(RELAY_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LED_HIJAU, OUTPUT);
  pinMode(LED_KUNING, OUTPUT);
  pinMode(LED_MERAH, OUTPUT);
  pinMode(CAM_TRIG_PIN, OUTPUT);

  // Kondisi Awal Aman
  digitalWrite(RELAY_PIN, RELAY_OFF);
  digitalWrite(BUZZER_PIN, LOW);
  digitalWrite(CAM_TRIG_PIN, LOW);

  // Inisialisasi Servo & DHT11
  pintuAir.attach(SERVO_PIN);
  pintuAir.write(0); // Posisi pintu tertutup (0 derajat)
  dht.begin();

  // Inisialisasi OLED I2C (alamat standar 0x3C)
  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println(F("OLED SSD1306 tidak terdeteksi!"));
    for (;;);
  }
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(10, 25);
  display.println("HYDROSHIELD READY");
  display.display();
  delay(1500);
}

float bacaJarakCM() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  long durasi = pulseIn(ECHO_PIN, HIGH, 30000); // Timeout 30ms
  if (durasi == 0) return 999.0;               // Tidak ada pantulan
  return durasi * 0.034 / 2.0;
}

void loop() {
  // 1. Baca semua sensor
  float jarakAir = bacaJarakCM();
  float suhu = dht.readTemperature();
  float lembap = dht.readHumidity();
  int nilaiPot = analogRead(POT_PIN);
  bool tombolRecDitekan = (digitalRead(BTN_REC_PIN) == LOW);

  // Konversi potensiometer (0-4095) menjadi batas ambang bahaya (10 cm - 100 cm)
  int batasBahaya = map(nilaiPot, 0, 4095, 10, 100);
  int batasSiaga = batasBahaya + 15;

  String statusSistem = "AMAN";
  bool triggerKamera = false;

  // 2. Logika Keputusan Status Ketinggian Air
  if (jarakAir <= batasBahaya) {
    // --- KONDISI BAHAYA ---
    statusSistem = "BAHAYA";
    digitalWrite(LED_HIJAU, LOW);
    digitalWrite(LED_KUNING, LOW);
    digitalWrite(LED_MERAH, HIGH);

    digitalWrite(RELAY_PIN, RELAY_ON);   // Nyalakan Pompa
    pintuAir.write(90);                  // Buka penuh katup servo (90 derajat)
    digitalWrite(BUZZER_PIN, HIGH);      // Bunyikan alarm
    triggerKamera = true;                // Picu foto ESP32-CAM
  } 
  else if (jarakAir <= batasSiaga) {
    // --- KONDISI SIAGA ---
    statusSistem = "SIAGA";
    digitalWrite(LED_HIJAU, LOW);
    digitalWrite(LED_KUNING, HIGH);
    digitalWrite(LED_MERAH, LOW);

    digitalWrite(RELAY_PIN, RELAY_OFF);  // Pompa standby
    pintuAir.write(45);                  // Buka setengah katup servo (45 derajat)
    digitalWrite(BUZZER_PIN, LOW);
  } 
  else {
    // --- KONDISI AMAN ---
    statusSistem = "AMAN";
    digitalWrite(LED_HIJAU, HIGH);
    digitalWrite(LED_KUNING, LOW);
    digitalWrite(LED_MERAH, LOW);

    digitalWrite(RELAY_PIN, RELAY_OFF);  // Pompa mati
    pintuAir.write(0);                   // Tutup katup servo (0 derajat)
    digitalWrite(BUZZER_PIN, LOW);
  }

  // 3. Cek Tombol Manual REC untuk memotret paksa via ESP32-CAM
  if (tombolRecDitekan) {
    statusSistem = "REC MANUAL";
    triggerKamera = true;
  }

  // Kirim sinyal trigger ke pin IO16 ESP32-CAM
  digitalWrite(CAM_TRIG_PIN, triggerKamera ? HIGH : LOW);

  // 4. Tampilkan Data di Layar OLED 0.96"
  display.clearDisplay();
  display.setCursor(0, 0);
  display.print("STATUS: ");
  display.println(statusSistem);
  display.drawLine(0, 10, 128, 10, SSD1306_WHITE);

  display.setCursor(0, 15);
  display.print("Jarak Air : ");
  display.print(jarakAir, 1);
  display.println(" cm");

  display.setCursor(0, 27);
  display.print("Batas Max : ");
  display.print(batasBahaya);
  display.println(" cm");

  display.setCursor(0, 39);
  display.print("Suhu/Lemb : ");
  if (isnan(suhu) || isnan(lembap)) {
    display.println("Err DHT11");
  } else {
    display.print(suhu, 1);
    display.print("C / ");
    display.print(lembap, 0);
    display.println("%");
  }

  display.setCursor(0, 52);
  display.print("CAM: ");
  display.println(triggerKamera ? "CAPTURE!" : "STANDBY");
  display.display();

  // Cetak ke Serial Monitor untuk debugging
  Serial.printf("Jarak: %.1f cm | Batas: %d cm | Suhu: %.1f C | Status: %s\n",
                jarakAir, batasBahaya, suhu, statusSistem.c_str());

  delay(300);
}