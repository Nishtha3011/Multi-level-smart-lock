
#include <SoftwareSerial.h>

// Nano RX=D2, TX=D3 for communication with Uno
SoftwareSerial unoLink(2, 3);

// Nano RX=D7, TX=D8 for SIM900A
SoftwareSerial gsm(7, 8);

const char PHONE_NUMBER[] = "+917876557416"; // Replace with your number

const char OTP_CHARS[] = "0123456789ABCD";
const byte OTP_LENGTH = 6;
const unsigned long OTP_VALID_MS = 120000UL;

String currentOTP = "";
unsigned long otpCreatedAt = 0;
bool otpActive = false;

void sendSMS(String message) {
  // Stop listening to Uno while communicating with GSM.
  unoLink.listen();

  gsm.listen();
  delay(100);

  gsm.println("AT+CMGF=1");
  delay(500);

  gsm.println("AT+CMGS=\"" + String(PHONE_NUMBER) + "\"");
  delay(500);

  gsm.print(message);
  gsm.write(26); // Ctrl+Z sends SMS

  delay(4000);

  // Return to Uno communication.
  unoLink.listen();
  delay(100);
}

void generateOTP() {
  currentOTP = "";

  for (byte i = 0; i < OTP_LENGTH; i++) {
    currentOTP += OTP_CHARS[random(0, sizeof(OTP_CHARS) - 1)];
  }

  otpCreatedAt = millis();
  otpActive = true;

  sendSMS("Smart Lock OTP: " + currentOTP +
          ". Valid for 2 minutes.");

  unoLink.println("OTP_READY");
}

void processUnoMessage(String message) {
  message.trim();

  if (message == "OTP_REQ") {
    generateOTP();
  }
  else if (message.startsWith("VERIFY:")) {
    String suppliedOTP = message.substring(7);

    if (otpActive &&
        millis() - otpCreatedAt < OTP_VALID_MS &&
        suppliedOTP == currentOTP) {

      otpActive = false;
      currentOTP = "";
      unoLink.println("UNLOCK");

      sendSMS("Smart Lock: Access granted.");
    }
    else {
      otpActive = false;
      currentOTP = "";
      unoLink.println("DENIED");

      sendSMS("Smart Lock: Invalid or expired OTP attempt.");
    }
  }
}

void setup() {
  unoLink.begin(9600);
  unoLink.setTimeout(100);

  gsm.begin(9600);
  randomSeed(analogRead(A0) + micros());

  gsm.listen();
  delay(1000);
  gsm.println("AT");
  delay(500);
  gsm.println("AT+CMGF=1");
  delay(500);

  unoLink.listen();
}

void loop() {
  if (otpActive && millis() - otpCreatedAt >= OTP_VALID_MS) {
    otpActive = false;
    currentOTP = "";
  }

  if (unoLink.available()) {
    String message = unoLink.readStringUntil('\n');
    processUnoMessage(message);
  }
}
