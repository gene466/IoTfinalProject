#include <Arduino.h>

const byte SIG_PIN = 7;  // Grove Ultrasonic Ranger V2.0, shared trigger and echo

unsigned long readEcho() {
  pinMode(SIG_PIN, OUTPUT);
  digitalWrite(SIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(SIG_PIN, HIGH);
  delayMicroseconds(12);
  digitalWrite(SIG_PIN, LOW);
  pinMode(SIG_PIN, INPUT);
  return pulseIn(SIG_PIN, HIGH, 30000UL);
}

void setup() {
  Serial.begin(115200);
}

void loop() {
  unsigned long echoes[5];
  byte count = 0;
  for (byte i = 0; i < 5; ++i) {
    unsigned long us = readEcho();
    if (us >= 2UL * 58 && us <= 350UL * 58) {
      byte j = count++;
      while (j && echoes[j - 1] > us) {
        echoes[j] = echoes[j - 1];
        --j;
      }
      echoes[j] = us;
    }
    delay(100);
  }
  if (count >= 3) {
    float cm = (echoes[(count - 1) / 2] + echoes[count / 2]) / 116.0;
    Serial.print(F("{\"distance_cm\":"));
    Serial.print(cm, 1);
    Serial.println(F("}"));
  } else {
    Serial.println(F("{\"error\":\"no_echo\"}"));
  }
  delay(500);
}
