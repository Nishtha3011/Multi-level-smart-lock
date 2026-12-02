
#include <Wire.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Keypad.h>
#include <SoftwareSerial.h>

// =============== RFID ===============
#define SS_PIN 10
#define RST_PIN 9

MFRC522 rfid(SS_PIN, RST_PIN);

const byte authorizedUID[] = {0x24, 0x5F, 0x28, 0x02};

// =============== DOOR LED ===============
#define LED_PIN 6

// =============== UNO <-> NANO ===============
// Uno D8 receives from Nano D3
// Uno D7 transmits to Nano D2
SoftwareSerial nanoLink(8, 7);

// =============== KEYPAD ===============
const byte ROWS = 4;
const byte COLS = 4;

char keys[ROWS][COLS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};

byte rowPins[ROWS] = {2, 3, 4, 5};
byte colPins[COLS] = {A0, A1, A2, A3};

Keypad keypad = Keypad(
  makeKeymap(keys), rowPins, colPins, ROWS, COLS
);

// =============== MPU6050 ===============
const byte MPU_ADDR = 0x68;

unsigned long lastMPURead = 0;
const unsigned long MPU_INTERVAL = 50;

// =============== OTP STATE ===============
String enteredOTP = "";

bool waitingForOTP = false;
bool verifyingOTP = false;

unsigned long otpStartTime = 0;
const unsigned long OTP_TIMEOUT = 120000UL;

// =============== DOOR STATE ===============
bool doorOpen = false;
unsigned long doorOpenTime = 0;
const unsigned long DOOR_OPEN_TIME = 5000UL;

// =============== PYTHON EVENTS ===============
void sendEvent(const char *message) {
  Serial.print("EVENT,");
  Serial.println(message);
}

// =============== RFID UID CHECK ===============
bool isAuthorizedCard() {
  if (rfid.uid.size != sizeof(authorizedUID)) {
    return false;
  }

  for (byte i = 0; i < sizeof(authorizedUID); i++) {
    if (rfid.uid.uidByte[i] != authorizedUID[i]) {
      return false;
    }
  }

  return true;
}

// =============== PRINT RFID UID ===============
void printRFIDUID() {
  Serial.print("EVENT,RFID_UID,");

  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) {
      Serial.print('0');
    }

    Serial.print(rfid.uid.uidByte[i], HEX);

    if (i < rfid.uid.size - 1) {
      Serial.print(' ');
    }
  }

  Serial.println();
}

// =============== MPU6050 READ ===============
// Python format: SENSOR,ax,ay,az,gx,gy,gz
void readMPU() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);

  if (Wire.endTransmission(false) != 0) {
    return;
  }

  byte count = Wire.requestFrom(
    MPU_ADDR, (byte)14, (byte)true
  );

  if (count != 14) {
    while (Wire.available()) {
      Wire.read();
    }
    return;
  }

  int16_t ax = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );
  int16_t ay = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );
  int16_t az = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );

  // Skip temperature bytes
  Wire.read();
  Wire.read();

  int16_t gx = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );
  int16_t gy = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );
  int16_t gz = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );

  Serial.print("SENSOR,");
  Serial.print(ax);
  Serial.print(',');
  Serial.print(ay);
  Serial.print(',');
  Serial.print(az);
  Serial.print(',');
  Serial.print(gx);
  Serial.print(',');
  Serial.print(gy);
  Serial.print(',');
  Serial.println(gz);
}

// =============== REQUEST OTP ===============
void requestOTP() {
  enteredOTP = "";
  waitingForOTP = true;
  verifyingOTP = false;
  otpStartTime = millis();

  nanoLink.println("OTP_REQ");

  sendEvent("OTP_REQUESTED");
}

// =============== PROCESS NANO RESPONSES ===============
void processNanoMessages() {
  while (nanoLink.available()) {
    String msg = nanoLink.readStringUntil('\n');
    msg.trim();

    if (msg == "OTP_READY") {
      sendEvent("OTP_SMS_SENT");
    }
    else if (msg == "UNLOCK") {
      waitingForOTP = false;
      verifyingOTP = false;
      enteredOTP = "";

      digitalWrite(LED_PIN, HIGH);
      doorOpen = true;
      doorOpenTime = millis();

      sendEvent("ACCESS_GRANTED");
    }
    else if (msg == "DENIED") {
      waitingForOTP = false;
      verifyingOTP = false;
      enteredOTP = "";

      digitalWrite(LED_PIN, LOW);
      doorOpen = false;

      sendEvent("ACCESS_DENIED");
    }
    else if (msg.length() > 0) {
      Serial.print("EVENT,NANO_MESSAGE,");
      Serial.println(msg);
    }
  }
}

// =============== KEYPAD OTP INPUT ===============
void handleKeypad() {
  if (!waitingForOTP || verifyingOTP) {
    return;
  }

  if (millis() - otpStartTime >= OTP_TIMEOUT) {
    waitingForOTP = false;
    enteredOTP = "";
    sendEvent("OTP_ENTRY_TIMEOUT");
    return;
  }

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key == '*') {
    enteredOTP = "";
    sendEvent("OTP_ENTRY_CLEARED");
  }
  else if (key == '#') {
    if (enteredOTP.length() == 6) {
      nanoLink.print("VERIFY:");
      nanoLink.println(enteredOTP);

      enteredOTP = "";
      verifyingOTP = true;

      sendEvent("OTP_SUBMITTED");
    }
    else {
      sendEvent("OTP_INCOMPLETE");
    }
  }
  else if (
    (key >= '0' && key <= '9') ||
    (key >= 'A' && key <= 'D')
  ) {
    if (enteredOTP.length() < 6) {
      enteredOTP += key;

      // Do not print the actual OTP to the terminal
      sendEvent("OTP_CHARACTER_ENTERED");
    }
  }
}

// =============== RFID SCANNING ===============
void handleRFID() {
  // Don't start another authentication during an active flow
  if (waitingForOTP || verifyingOTP || doorOpen) {
    return;
  }

  if (!rfid.PICC_IsNewCardPresent()) {
    return;
  }

  if (!rfid.PICC_ReadCardSerial()) {
    sendEvent("RFID_READ_FAILED");
    return;
  }

  printRFIDUID();

  if (isAuthorizedCard()) {
    sendEvent("RFID_AUTHORIZED");
    requestOTP();
  }
  else {
    sendEvent("RFID_UNAUTHORIZED");
  }

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
}

// =============== DOOR TIMER ===============
void updateDoorState() {
  if (
    doorOpen &&
    millis() - doorOpenTime >= DOOR_OPEN_TIME
  ) {
    digitalWrite(LED_PIN, LOW);
    doorOpen = false;

    sendEvent("DOOR_RELOCKED");
  }
}

// =============== SETUP ===============
void setup() {
  // USB serial to Python
  Serial.begin(115200);

  // Separate serial link to Nano
  nanoLink.begin(9600);
  nanoLink.setTimeout(30);

  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  // Initialize MPU6050
  Wire.begin();

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B);
  Wire.write(0x00);
  byte mpuStatus = Wire.endTransmission();

  if (mpuStatus == 0) {
    sendEvent("MPU6050_READY");
  }
  else {
    sendEvent("MPU6050_ERROR");
  }

  // Initialize RFID
  SPI.begin();
  rfid.PCD_Init();
  delay(100);

  byte version = rfid.PCD_ReadRegister(rfid.VersionReg);

  if (version == 0x00 || version == 0xFF) {
    sendEvent("RFID_READER_CHECK_WIRING");
  }
  else {
    sendEvent("RFID_READER_READY");
  }

  sendEvent("SMART_LOCK_READY");
}

// =============== MAIN LOOP ===============
void loop() {
  // 1. Read sensor periodically
  if (millis() - lastMPURead >= MPU_INTERVAL) {
    lastMPURead = millis();
    readMPU();
  }

  // 2. Process Nano responses
  processNanoMessages();

  // 3. Handle keypad
  handleKeypad();

  // 4. Update door state
  updateDoorState();

  // 5. Check RFID
  handleRFID();
}
