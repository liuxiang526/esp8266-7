#include <Arduino.h>
#include <DHT.h>
#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include "dashboard.h"
#if __has_include("wifi_local.h")
#include "uplink.h"
#define NETWORK_NODE
#elif NODE_ID != 1
#error "Create src/wifi_local.h before building a network node"
#endif
#include "panel.h"

RoomClock displayTime{};

DHT dht(D2, DHT11);
ESP8266WebServer server(80);
constexpr char ssid[] = "DHT11-8266";
#include "secrets.h"
uint32_t lastRead = 0;
char reading[96] = "{\"state\":\"starting\"}";

void setup() {
    Serial.begin(115200);
    if (NODE_ID != 3) dht.begin();
    WiFi.persistent(false);
#ifdef NETWORK_NODE
    WiFi.mode(NODE_ID==1 ? WIFI_AP_STA : WIFI_STA);
    uplink::begin();
    if (NODE_ID!=1) return;
#else
    WiFi.mode(WIFI_AP);
#endif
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
    panel::begin();
}

void loop() {
#ifdef NETWORK_NODE
    uplink::tick(displayTime);
    if (NODE_ID==3) return;
#endif
    if (NODE_ID==1) {
        panel::tick(displayTime);
        server.handleClient();
    }
    uint32_t now = millis();
    if (now - lastRead < 2000) return;
    lastRead = now;
#if NODE_ID == 2
    // Space ADC reads apart so WiFi can run between conversions.
    uint32_t sum = 0;
    for (int i = 0; i < 8; ++i) {
        sum += analogRead(A0);
        delay(10);
    }
    const unsigned raw = (sum + 4) / 8;
    // ESP002: flashlight and covered averages, rounded to ADC counts.
    constexpr unsigned bright = 82, dark = 833;
    constexpr unsigned span = dark - bright;
    const unsigned brightness = raw <= bright ? 100u : raw >= dark ? 0u :
        ((dark - raw) * 100u + span / 2) / span;
    Serial.printf("ESP002 A0=%u  Light=%u%% (relative)\n", raw, brightness);
#endif
    float h = dht.readHumidity();
    float t = dht.readTemperature();
#ifdef NETWORK_NODE
    #if NODE_ID == 2
    uplink::report(t,h,brightness);
#else
    uplink::report(t,h);
#endif
#endif
    if (NODE_ID==1) panel::update(t, h);
    if (isnan(h) || isnan(t)) {
        strcpy(reading, "{\"state\":\"error\"}");
        Serial.println("Read failed. Check D2, VCC and GND.");
        return;
    }
    snprintf(reading, sizeof(reading), "{\"state\":\"ok\",\"t\":%.1f,\"h\":%.1f,\"id\":%lu}", t, h, (unsigned long)now);
    Serial.printf("Temperature: %.1f C  Humidity: %.1f %%\n", t, h);
}
