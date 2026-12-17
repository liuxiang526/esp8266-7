#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>

// Enter a local SSID over USB serial. No credentials or SSID saved to flash.
String target;

// Inspect the advertised portal locally. Never log its session query or
// treat an unauthenticated redirect as permission to send credentials.
static void reportPortal(String response) {
    response.toLowerCase();
    response.replace("\\/","/");
    int path=response.indexOf("/eportal/");
    if (path<0) {
        Serial.println("Portal: unknown entry; login disabled");
        return;
    }
    int start=response.lastIndexOf("http",path);
    if (start>=0 && response.startsWith("http://",start)) {
        Serial.println("Portal: HTTP entry; login blocked");
    } else if (start>=0 && response.startsWith("https://",start)) {
        Serial.println("Portal: HTTPS entry; identity not verified; login disabled");
    } else {
        Serial.println("Portal: unknown scheme; login disabled");
    }
}

void setup() {
    Serial.begin(115200);
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(false);
    WiFi.setMinSecurity(WIFI_AUTH_OPEN);
    Serial.println("Enter open SSID and optional HTTPS host separated by a space");
}

String host;
void loop() {
    if (!target.length()) {
        if (!Serial.available()) { delay(50); return; }
        target = Serial.readStringUntil('\n');
        target.trim();
        int split=target.indexOf(' ');
        if (split>0) {
            host=target.substring(split+1);
            target.remove(split);
        }
        if (target.length()>32) target="";
        if (!target.length()) return;
    }
    if (!WiFi.isConnected()) {
        int count=WiFi.scanNetworks(false,false,false,300,0,target.c_str());
        int best=-1;
        for (int i=0; i<count; ++i) {
            if (WiFi.SSID(i)!=target) continue;
            Serial.printf("Match ch=%d RSSI=%d dBm open=%d\n",WiFi.channel(i),WiFi.RSSI(i),
                          WiFi.encryptionType(i)==WIFI_AUTH_OPEN);
            if (WiFi.encryptionType(i)==WIFI_AUTH_OPEN &&
                (best<0 || WiFi.RSSI(i)>WiFi.RSSI(best))) best=i;
        }
        if (best>=0) {
            WiFi.begin(target.c_str(),nullptr,WiFi.channel(best),WiFi.BSSID(best));
            for (int k=0;k<60 && !WiFi.isConnected();++k) delay(250);
        }
        WiFi.scanDelete();
        if (!WiFi.isConnected()) {
            Serial.printf("No connection: matches=%d status=%d\n",count,int(WiFi.status()));
            WiFi.disconnect();
            delay(15000);
            return;
        }
    }
    Serial.printf("IP=%s gateway=%s RSSI=%d\n",WiFi.localIP().toString().c_str(),
                  WiFi.gatewayIP().toString().c_str(),WiFi.RSSI());
    WiFiClient tcp;
    HTTPClient http;
    http.setConnectTimeout(5000);
    http.setTimeout(5000);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    if (http.begin(tcp,"http://www.msftconnecttest.com/connecttest.txt")) {
        int code=http.GET();
        String body;
        if (code==200) {
            auto *stream=http.getStreamPtr();
            uint32_t start=millis();
            while (body.length()<2048 && millis()-start<2000) {
                if (stream->available()) body+=char(stream->read());
                else if (!stream->connected()) break;
                else delay(5);
            }
        }
        bool expected=body.indexOf("Microsoft Connect Test")>=0;
        body.toLowerCase();
        if (code>=300 && code<400) reportPortal(http.getLocation());
        else if (body.indexOf("eportal")>=0 || body.indexOf("wlanuserip")>=0)
            reportPortal(body);
        Serial.printf("HTML=%d portal_marker=%d\n",body.indexOf("<html")>=0,
                      body.indexOf("eportal")>=0 || body.indexOf("wlanuserip")>=0);
        Serial.printf("HTTP=%d result=%s\n",code,expected?"expected response":
            (code>=300 && code<400?"redirect (possible portal)":"internet unconfirmed"));
        http.end();
    }
    if (host.length()) {
        WiFiClient probe;
        Serial.printf("TCP 443 connected=%d\n",probe.connect(host.c_str(),443,5000));
        probe.stop();
    }
    delay(30000);
}
