#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h> // LCD library

#define SS_PIN  5
#define RST_PIN 27
#define BUZZER_PIN 26  // Added buzzer pin

MFRC522 rfid(SS_PIN, RST_PIN);
WiFiClientSecure client;

// WiFi
const char* ssid = "M12";
const char* password = "11111110";

// Google Script
const char* host = "script.google.com";
const int httpsPort = 443;
String GAS_ID = "AKfycbzueZrLZ0miYJd_lhlily-Ji9sDMFBDyLDBI8BwX-HvzZucuLkS7ml7bX3zszpt6a6T";

// ---------- Student Structure ----------
struct Student {
  String uid;
  String name;
  String id;
  bool inside;
};

// ---------- Student Database ----------
Student students[] = {
  {"1D05DC05", "ASHISH", "S001", false},
  {"1AA390C1", "SAKSHI", "S002", false}
};

const int studentCount = sizeof(students) / sizeof(students[0]);

unsigned long lastScanTime = 0;
const unsigned long scanDelay = 3000; // 3 sec debounce

// ---------- LCD ----------
LiquidCrystal_I2C lcd(0x27, 16, 2); // 16x2 LCD

// ----------------------------------------------------
void setup() {
  Serial.begin(115200);
  SPI.begin();
  rfid.PCD_Init();

  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);

  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0); // column 0, row 0
  lcd.print("SMART ATTENDENCE");
  lcd.setCursor(0, 1); // column 0, row 1
  lcd.print("    SYSTEM");
  delay(2000);
  lcd.clear();
  lcd.print("Scan Card...");

  WiFi.begin(ssid, password);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected");
  Serial.println(WiFi.localIP());

  client.setInsecure(); // HTTPS
}

// ----------------------------------------------------
void loop() {

  if (millis() - lastScanTime < scanDelay) return;
  if (!rfid.PICC_IsNewCardPresent()) return;
  if (!rfid.PICC_ReadCardSerial()) return;

  lastScanTime = millis();

  // Read UID
  String uid = "";
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) uid += "0";
    uid += String(rfid.uid.uidByte[i], HEX);
  }
  uid.toUpperCase();

  Serial.println("\nUID: " + uid);

  // Match student
  for (int i = 0; i < studentCount; i++) {

    if (uid == students[i].uid) {

      String status;

      // ---- ENTRY / LEAVE LOGIC ----
      if (!students[i].inside) {
        status = "ENTRY";
        students[i].inside = true;
      } else {
        status = "LEAVE";
        students[i].inside = false;
      }

      Serial.println("Name: " + students[i].name);
      Serial.println("ID: " + students[i].id);
      Serial.println("Status: " + status);
      

      // -------- LCD DISPLAY --------
      lcd.clear();
      lcd.print(students[i].name);
      lcd.setCursor(0, 1);
      lcd.print(status);

      // -------- BUZZER --------
      digitalWrite(BUZZER_PIN, HIGH);
      delay(200);   // short beep
      digitalWrite(BUZZER_PIN, LOW);

      sendData(uid, students[i].name, students[i].id, status);
      delay(1000);
       lcd.clear();
      lcd.setCursor(0, 0);
       lcd.print("Scan Card...");
      

      rfid.PICC_HaltA();
      rfid.PCD_StopCrypto1();
      return;
    }
  }

  Serial.println("Unknown Card");
}

// ----------------------------------------------------
void sendData(String uid, String name, String id, String status) {

  if (!client.connect(host, httpsPort)) {
    Serial.println("Connection failed");
    return;
  }

  String url = "/macros/s/" + GAS_ID + "/exec";
  url += "?uid=" + uid;
  url += "&name=" + name;
  url += "&id=" + id;
  url += "&status=" + status;

  client.print(String("GET ") + url + " HTTP/1.1\r\n" +
               "Host: " + host + "\r\n" +
               "User-Agent: ESP32\r\n" +
               "Connection: close\r\n\r\n");

  // ----- Read response properly -----
  unsigned long timeout = millis();
  while (client.connected() && millis() - timeout < 5000) {
    if (client.available()) {
      String line = client.readStringUntil('\n');
      Serial.println("Response: " + line);
    }
  }

  client.stop();
}
