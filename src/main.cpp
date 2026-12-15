#include <Arduino.h>
#include <DHT.h>
#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include "dashboard.h"
#include "panel.h"

DHT dht(D2, DHT11);
ESP8266WebServer server(80);
constexpr char ssid[] = "DHT11-8266";
#include "secrets.h"
uint32_t lastRead = 0;
char reading[96] = "{\"state\":\"starting\"}";

void setup() {
    Serial.begin(115200);
    dht.begin();
    WiFi.persistent(false);
    WiFi.mode(WIFI_AP);
    bool ap = WiFi.softAP(ssid, password);
    if (ap) {
        Serial.printf("\nWiFi: %s  http://%s/\n", ssid, WiFi.softAPIP().toString().c_str());
        server.on("/", HTTP_GET, []() {
            server.send_P(200, PSTR("text/html; charset=utf-8"), dashboard);
        });
        server.on("/data", HTTP_GET, []() {
            server.sendHeader("Cache-Control", "no-store");
            server.send(200, "application/json", reading);
        });
        server.begin();
        Serial.println("HTTP server ready");
    } else {
        Serial.println("WiFi AP failed");
    }
    panel::begin(ap);
}

void loop() {
    server.handleClient();
    uint32_t now = millis();
    if (now - lastRead < 2000) return;
    lastRead = now;
    float h = dht.readHumidity();
    float t = dht.readTemperature();
    panel::update(t, h);
    if (isnan(h) || isnan(t)) {
        strcpy(reading, "{\"state\":\"error\"}");
        Serial.println("Read failed. Check D2, VCC and GND.");
        return;
    }
    snprintf(reading, sizeof(reading), "{\"state\":\"ok\",\"t\":%.1f,\"h\":%.1f,\"id\":%lu}", t, h, (unsigned long)now);
    Serial.printf("Temperature: %.1f C  Humidity: %.1f %%\n", t, h);
}
