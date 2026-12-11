#include <WiFi.h>
#include <PubSubClient.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <DHT.h>
#include <ESP32Servo.h>

// --- KONFIGURASI WIFI HOTSPOT (WAJIB 2.4 GHz) ---
const char* WIFI_SSID = "Firmannnn😎";
const char* WIFI_PASSWORD = "12345678910";

// --- KONFIGURASI MQTT (SAMAKAN DENGAN .env DASHBOARD) ---
const char* MQTT_BROKER = "broker.emqx.io";
const int MQTT_PORT = 1883;
const char* MQTT_TOPIC_PREFIX = "hydroshield/firman";
const char* MQTT_DEVICE_ID = "esp32-01";

String topicTelemetry = String(MQTT_TOPIC_PREFIX) + "/" + MQTT_DEVICE_ID + "/telemetry";
String topicStatus = String(MQTT_TOPIC_PREFIX) + "/" + MQTT_DEVICE_ID + "/status";
String topicCmd = String(MQTT_TOPIC_PREFIX) + "/" + MQTT_DEVICE_ID + "/cmd";

WiFiClient espClient;
PubSubClient mqttClient(espClient);

unsigned long lastWifiAttemptMs = 0;
unsigned long lastMqttAttemptMs = 0;
unsigned long lastTelemetryMs = 0;
const unsigned long WIFI_RETRY_INTERVAL_MS = 10000;
const unsigned long MQTT_RETRY_INTERVAL_MS = 5000;
const unsigned long TELEMETRY_INTERVAL_MS = 1000;

// --- STATE KONTROL JARAK JAUH (CMD DARI DASHBOARD / AI) ---
bool manualMode = false;
bool manualPompa = false;
int manualServo = 0;
bool manualBuzzer = false;
bool hasBatasOverride = false;
int batasBahayaOverride = 30;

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
#define POT_PIN 34      // D34 (ADC1)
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

bool extractBoolField(const String& json, const char* key, bool currentVal) {
  String pattern = String("\"") + key + "\":";
  int idx = json.indexOf(pattern);
  if (idx < 0) return currentVal;
  String rest = json.substring(idx + pattern.length());
  rest.trim();
  if (rest.startsWith("true")) return true;
  if (rest.startsWith("false")) return false;
  return currentVal;
}

int extractIntField(const String& json, const char* key, int currentVal, bool* found) {
  *found = false;
  String pattern = String("\"") + key + "\":";
  int idx = json.indexOf(pattern);
  if (idx < 0) return currentVal;
  String rest = json.substring(idx + pattern.length());
  rest.trim();
  int endIdx = 0;
  while (endIdx < (int)rest.length() && (isDigit(rest[endIdx]) || rest[endIdx] == '-')) {
    endIdx++;
  }
  if (endIdx == 0) return currentVal;
  *found = true;
  return rest.substring(0, endIdx).toInt();
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  if (String(topic) != topicCmd) return;

  String msg;
  msg.reserve(length + 1);
  for (unsigned int i = 0; i < length; i++) {
    msg += (char)payload[i];
  }
  Serial.print("CMD diterima: ");
  Serial.println(msg);

  if (msg.indexOf("\"mode\":\"auto\"") >= 0 || msg.indexOf("\"mode\": \"auto\"") >= 0) {
    manualMode = false;
    hasBatasOverride = false;
  } else if (msg.indexOf("\"mode\":\"manual\"") >= 0 || msg.indexOf("\"mode\": \"manual\"") >= 0) {
    manualMode = true;
  }

  bool foundBatas = false;
  int newBatas = extractIntField(msg, "batas_bahaya", batasBahayaOverride, &foundBatas);
  if (foundBatas && newBatas >= 10 && newBatas <= 100) {
    hasBatasOverride = true;
    batasBahayaOverride = newBatas;
  }

  if (manualMode) {
    manualPompa = extractBoolField(msg, "pompa", manualPompa);
    manualBuzzer = extractBoolField(msg, "buzzer", manualBuzzer);
    bool foundServo = false;
    int newServo = extractIntField(msg, "servo", manualServo, &foundServo);
    if (foundServo && (newServo == 0 || newServo == 45 || newServo == 90)) {
      manualServo = newServo;
    }
  }
}

void setupWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.persistent(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("Menghubungkan WiFi");
  unsigned long startWait = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startWait < 10000) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("WiFi terhubung, IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("WiFi belum terhubung, akan dicoba ulang otomatis.");
  }
}

void ensureConnectivity() {
  unsigned long now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiAttemptMs >= WIFI_RETRY_INTERVAL_MS) {
      lastWifiAttemptMs = now;
      Serial.println("WiFi terputus, mencoba reconnect...");
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
    return;
  }

  if (mqttClient.connected()) return;
  if (now - lastMqttAttemptMs < MQTT_RETRY_INTERVAL_MS) return;
  lastMqttAttemptMs = now;

  String clientId =
    String("hydroshield-") + MQTT_DEVICE_ID + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.print("Menghubungkan MQTT ke ");
  Serial.println(MQTT_BROKER);

  // LWT: broker otomatis publish "offline" (QoS 1, retained) jika ESP32 putus mendadak
  if (mqttClient.connect(clientId.c_str(), topicStatus.c_str(), 1, true, "offline")) {
    Serial.println("MQTT terhubung!");
    mqttClient.publish(topicStatus.c_str(), "online", true);
    mqttClient.subscribe(topicCmd.c_str(), 1);
  } else {
    Serial.print("MQTT gagal, rc=");
    Serial.println(mqttClient.state());
  }
}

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
  pintuAir.write(0);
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

  setupWiFi();
  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setKeepAlive(30);
  mqttClient.setBufferSize(512);
  mqttClient.setCallback(onMqttMessage);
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

void publishTelemetry(
  float jarakAir,
  float suhu,
  float lembap,
  int batasBahaya,
  int batasSiaga,
  const String& statusSistem,
  bool pompaMenyala,
  int posisiServo,
  bool buzzerNyala,
  bool triggerKamera
) {
  if (!mqttClient.connected()) return;

  String suhuStr = isnan(suhu) ? "null" : String(suhu, 1);
  String lembapStr = isnan(lembap) ? "null" : String(lembap, 0);
  bool sensorError = (jarakAir >= 999.0);

  char payload[384];
  snprintf(
    payload,
    sizeof(payload),
    "{\"jarak_cm\":%.1f,\"suhu\":%s,\"lembap\":%s,\"batas_bahaya\":%d,\"batas_siaga\":%d,"
    "\"status\":\"%s\",\"pompa\":%s,\"servo\":%d,\"buzzer\":%s,\"kamera\":%s,"
    "\"sensor_error\":%s,\"uptime_ms\":%lu}",
    jarakAir,
    suhuStr.c_str(),
    lembapStr.c_str(),
    batasBahaya,
    batasSiaga,
    statusSistem.c_str(),
    pompaMenyala ? "true" : "false",
    posisiServo,
    buzzerNyala ? "true" : "false",
    triggerKamera ? "true" : "false",
    sensorError ? "true" : "false",
    millis()
  );

  mqttClient.publish(topicTelemetry.c_str(), payload);
}

void loop() {
  ensureConnectivity();
  mqttClient.loop();

  // 1. Baca semua sensor
  float jarakAir = bacaJarakCM();
  float suhu = dht.readTemperature();
  float lembap = dht.readHumidity();
  int nilaiPot = analogRead(POT_PIN);
  bool tombolRecDitekan = (digitalRead(BTN_REC_PIN) == LOW);

  // Konversi potensiometer (0-4095) menjadi batas ambang bahaya (10 cm - 100 cm)
  int batasBahaya = hasBatasOverride ? batasBahayaOverride : map(nilaiPot, 0, 4095, 10, 100);
  int batasSiaga = batasBahaya + 15;

  String statusSistem = "AMAN";
  bool pompaMenyala = false;
  int posisiServo = 0;
  bool buzzerNyala = false;
  bool triggerKamera = false;

  // 2. Logika Status Ketinggian Air
  if (jarakAir <= batasBahaya) {
    statusSistem = "BAHAYA";
    pompaMenyala = true;
    posisiServo = 90;
    buzzerNyala = true;
    triggerKamera = true;
  } else if (jarakAir <= batasSiaga) {
    statusSistem = "SIAGA";
    posisiServo = 45;
  } else {
    statusSistem = "AMAN";
    posisiServo = 0;
  }

  // 3. Jika mode manual / trigger AI aktif via topic cmd, ikuti perintah terakhir
  if (manualMode) {
    pompaMenyala = manualPompa;
    posisiServo = manualServo;
    buzzerNyala = manualBuzzer;
    if (pompaMenyala || posisiServo == 90) {
      triggerKamera = true;
    }
  }

  // Sinkronkan LED indikator dengan kondisi aktif
  if (pompaMenyala || posisiServo == 90 || (!manualMode && statusSistem == "BAHAYA")) {
    digitalWrite(LED_HIJAU, LOW);
    digitalWrite(LED_KUNING, LOW);
    digitalWrite(LED_MERAH, HIGH);
  } else if (posisiServo == 45 || (!manualMode && statusSistem == "SIAGA")) {
    digitalWrite(LED_HIJAU, LOW);
    digitalWrite(LED_KUNING, HIGH);
    digitalWrite(LED_MERAH, LOW);
  } else {
    digitalWrite(LED_HIJAU, HIGH);
    digitalWrite(LED_KUNING, LOW);
    digitalWrite(LED_MERAH, LOW);
  }

  digitalWrite(RELAY_PIN, pompaMenyala ? RELAY_ON : RELAY_OFF);
  pintuAir.write(posisiServo);
  digitalWrite(BUZZER_PIN, buzzerNyala ? HIGH : LOW);

  // 4. Cek Tombol Manual REC untuk memotret paksa via ESP32-CAM
  if (tombolRecDitekan) {
    statusSistem = "REC MANUAL";
    triggerKamera = true;
  }
  digitalWrite(CAM_TRIG_PIN, triggerKamera ? HIGH : LOW);

  // 5. Kirim telemetry MQTT tiap 1 detik
  unsigned long now = millis();
  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    publishTelemetry(
      jarakAir,
      suhu,
      lembap,
      batasBahaya,
      batasSiaga,
      statusSistem,
      pompaMenyala,
      posisiServo,
      buzzerNyala,
      triggerKamera
    );
  }

  // 6. Tampilkan Data di Layar OLED 0.96"
  display.clearDisplay();
  display.setCursor(0, 0);
  display.print(manualMode ? "AI/MAN: " : "STATUS: ");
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
  display.print(triggerKamera ? "CAPTURE!" : "STANDBY");
  display.print(" | ");
  display.println(mqttClient.connected() ? "MQTT" : "OFF");
  display.display();

  Serial.printf(
    "Jarak: %.1f cm | Batas: %d cm | Suhu: %.1f C | Status: %s | Mode: %s | MQTT: %s\n",
    jarakAir,
    batasBahaya,
    suhu,
    statusSistem.c_str(),
    manualMode ? "MANUAL/AI" : "AUTO",
    mqttClient.connected() ? "OK" : "OFF"
  );

  delay(250);
}
