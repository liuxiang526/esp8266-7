#pragma once
#include <ESP8266WiFi.h>
#include <WiFiUdp.h>
#include "wifi_local.h"
#include "room_clock.h"
#include "outputs.h"

namespace uplink {
constexpr uint8_t id = NODE_ID;
static_assert(id >= 1 && id <= 3, "Unknown node");
constexpr uint16_t port = 18080;
WiFiClient client;
uint32_t lastTry, lastBeat, lastData, lastWifi;
bool linked=false, led=false;
uint32_t lastSyncRequest;
uint8_t command[13], used=0;

void begin() {
    if (id==3) {
        outputs::begin();
        digitalWrite(LED_BUILTIN,HIGH);
        pinMode(LED_BUILTIN,OUTPUT);
    }
    WiFi.setAutoReconnect(true);
    WiFi.begin(reinterpret_cast<const char*>(stationName),
               reinterpret_cast<const char*>(stationKey));
    client.setTimeout(800);
    lastTry=millis()-3000;
    lastWifi=millis();
    Serial.printf("\nESP%03u joining WiFi\n",unsigned(id));
}

bool sendFrame(uint8_t type, const uint8_t *payload=nullptr, uint8_t len=0) {
    uint8_t buf[14]={0xaa,0x55,1,type,0,id,0,len};
    if (len>5) return false;
    if (len) memcpy(buf+8,payload,len);
    for (int i=0;i<8+len;i++) buf[8+len]^=buf[i];
    if (client.write(buf,9+len)==size_t(9+len)) return true;
    client.abort();
    linked=false;
    return false;
}

void report(float t, float h, uint8_t light=0) {
    if (!linked || id==3) return;
    if (isnan(t) || isnan(h)) {
        if (id==2) {
            if (millis()-lastData>=5000 && sendFrame(6,&light,1)) {
                lastData=millis();
                Serial.printf("TX ESP002 light=%u%% DHT unavailable\n",unsigned(light));
            }
        } else sendFrame(6);
        return;
    }
    if (millis()-lastData<5000) return;
    uint16_t a=uint16_t(lroundf(t*10)), b=uint16_t(lroundf(h*10));
    uint8_t payload[]={uint8_t(a>>8),uint8_t(a),uint8_t(b>>8),uint8_t(b),light};
    if (sendFrame(2,payload,id==2 ? 5 : 4)) {
        lastData=millis();
        Serial.printf("TX ESP%03u %.1f C %.1f %%\n",unsigned(id),t,h);
    }
}

void ack() {
    uint8_t state=led;
    sendFrame(5,&state,1);
}

// Only accept a query from the DHCP hotspot on the station interface.
WiFiUDP udp;
bool listening=false;
bool discovered=false;
uint32_t joined=0;

void discover(uint32_t now) {
    if (id==3) return;
    if (!listening) {
        listening=udp.begin(18084);
        if (!listening) return;
        joined=now;
    }
    int size=udp.parsePacket();
    if (size<=0) return;
    char buf[32]={};
    IPAddress peer=udp.remoteIP();
    uint16_t source=udp.remotePort();
    int n=udp.read(buf,sizeof(buf)-1);
    if (peer!=WiFi.gatewayIP() || size!=28 || n!=28 ||
        memcmp(buf,"ESP7? ",6) || memcmp(buf+22," 18080",6)) return;
    for (int i=6;i<22;i++)
        if (!((buf[i]>='0' && buf[i]<='9') || (buf[i]>='a' && buf[i]<='f'))) return;
    buf[4]='!';
    buf[23]=char('0'+id);
    if (udp.beginPacket(peer,source)) {
        udp.write(reinterpret_cast<const uint8_t*>(buf),24);
        if (udp.endPacket()) discovered=true;
    }
}

void tick(RoomClock &clock) {
    uint32_t now=millis();
    if (id==3) outputs::tick(linked && WiFi.isConnected() && client.connected());
    if (!WiFi.isConnected()) {
        if (listening) udp.stop();
        listening=discovered=false;
        if (linked) client.abort();
        linked=false;
        if (now-lastWifi>=15000) {
            Serial.printf("WiFi status=%d, retry\n",int(WiFi.status()));
            WiFi.reconnect();
            lastWifi=now;
        }
        return;
    }
    lastWifi=now;
    discover(now);
    // Keep compatibility with gateways that only accept TCP.
    if (!linked && id!=3 && listening && !discovered && now-joined<5500) return;
    if (!client.connected()) {
        linked=false;
        if (now-lastTry<3000) return;
        lastTry=now;
        IPAddress host=WiFi.gatewayIP();
        Serial.printf("STA %s -> %s:%u\n",WiFi.localIP().toString().c_str(),
                      host.toString().c_str(),unsigned(port));
        if (!client.connect(host,port)) return;
        client.setNoDelay(true);
        used=0;
        if (!sendFrame(1)) return;
        linked=true;
        lastSyncRequest=now-60000u;
        lastBeat=now;
        lastData=now-5000;
        Serial.printf("TCP ESP%03u connected\n",unsigned(id));
        if (id==3) {
            const uint8_t ready=3;
            if (!sendFrame(10,&ready,1)) return;
        }
    }
    if (id==1 && now-lastSyncRequest>=60000u) {
        if (!sendFrame(7)) return;
        lastSyncRequest=now;
    }
    if (now-lastBeat>=5000) {
        lastBeat=now;
        if (!sendFrame(3)) return;
    }
    for (int i=0;i<40 && client.available();++i) {
        int v=client.read();
        if (v<0) break;
        command[used++]=uint8_t(v);
        if (used<4) continue;
        const uint8_t length=(id==1 || command[3]==15) ? 13 : (command[3]==14 ? 11 : 10);
        if (used!=length) continue;
        used=0;
        if (id==1) {
            if (!room_sync(&clock,command,millis())) {
                client.abort();
                linked=false;
                return;
            }
            unsigned sec=clock.phase/1000;
            Serial.printf("PC time %02u:%02u:%02u UTC+8\n",sec/3600,sec/60%60,sec%60);
            continue;
        }
        const uint8_t prefix[]={0xaa,0x55,1,command[3],0,3,0,uint8_t(length-9)};
        uint8_t sum=0;
        for (uint8_t i=0;i<length;++i) sum^=command[i];
        bool valid=id==3 && !memcmp(command,prefix,8) && !sum;
        if (valid && (command[3]==14 || command[3]==15)) {
            int16_t temp=int16_t((uint16_t(command[8])<<8)|command[9]);
            const bool extended=command[3]==15;
            uint8_t mode=extended?command[10]:0, start=extended?command[11]:18;
            outputs::motor.receive(millis(),temp,mode,start);
            outputs::updateMotor(true);
            uint8_t status=outputs::motorState();
            Serial.printf("TEMP relay tenths=%d local IN4=%u\n",int(temp),unsigned(status));
            uint8_t reply[]={status,mode,start};
            if (!sendFrame(13,reply,extended?3:1)) return;
            continue;
        }
        if (valid && (command[3]==9 || command[3]==11) && (command[8]&127)<=100) {
            bool night=command[3]==11;
            outputs::set(command[8],night);
            uint8_t status[]={outputs::level,uint8_t(night),uint8_t(outputs::blink)};
            if (!sendFrame(10,status,3)) return;
            continue;
        }
        if (!valid || command[3]!=4 || command[8]>1) {
            client.abort();
            linked=false;
            return;
        }
        led=command[8];
        digitalWrite(LED_BUILTIN,led?LOW:HIGH);
        Serial.printf("LED %s\n",led?"ON":"OFF");
        ack();
    }
}
}
