#pragma once
#include <Arduino.h>

// ULN2003APG IN1..4. Motor is locked out until its current is verified.
namespace outputs {
constexpr uint8_t lamp=D5, spare=D6, night=D7, fan=D1, alarm=D2;
uint32_t lastCommand;
bool active=false, blink=false;
uint8_t level=0;
void off() {
    analogWrite(lamp,0);
    analogWrite(night,0);
    digitalWrite(spare,LOW);
    digitalWrite(alarm,LOW);
    digitalWrite(fan,LOW);
    level=0;
    active=blink=false;
}
void begin() {
    for (auto pin : {fan,spare,lamp,night,alarm}) {
        digitalWrite(pin,LOW);
        pinMode(pin,OUTPUT);
    }
    analogWriteRange(1000);
    off();
}
void set(uint8_t value,bool dimNight) {
    level=value & 127;
    blink=value & 128;
    analogWrite(lamp,level*10);
    analogWrite(night,dimNight ? 150 : 0);
    digitalWrite(fan,LOW);
    digitalWrite(alarm,blink ? HIGH : LOW);
    lastCommand=millis();
    active=true;
    Serial.printf("ESP003 A=%u%% B=off C=%u%% IN4=locked alarm=%s\n",unsigned(level),
                  dimNight ? 15u : 0u,blink?"blink":"off");
}
// Local bench test only. Sample pin levels, never energize the motor.
void bench() {
    off();
    for (auto pin : {lamp,night,alarm}) {
        if (pin==alarm) digitalWrite(pin,HIGH);
        else analogWrite(pin,pin==lamp ? 500 : 150);
        delay(250);
        unsigned highs=0, samples=0, motorHigh=0;
        uint32_t start=micros();
        while (micros()-start<120000u) {
            highs+=digitalRead(pin);
            motorHigh+=digitalRead(fan);
            ++samples;
            delayMicroseconds(37);
            if (samples%128==0) yield();
        }
        Serial.printf("TEST GPIO%u high=%u%% D1_high_samples=%u\n",
                      unsigned(pin),highs*100/samples,motorHigh);
        delay(400);
        off();
    }
    Serial.println("TEST complete; waiting for gateway");
}
void tick(bool online) {
    if (Serial.available() && Serial.read()=='T') bench();
    if (active && (!online || millis()-lastCommand>=15000u)) {
        off();
        Serial.println("ESP003 outputs off: link timeout");
    }
    if (blink) digitalWrite(alarm,(millis()/500)%2);
}
}
