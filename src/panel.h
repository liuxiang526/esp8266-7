#pragma once
#include <Adafruit_GFX.h>
#include <Adafruit_ST7735.h>

namespace panel {
// Hardware SPI: SCK D5, MOSI D7. CS, RS/DC, RES:
Adafruit_ST7735 lcd(D8, D1, D0);
constexpr uint16_t bg=0x0863, orange=0xFD25, blue=0x45FF, muted=0x9D56;
constexpr int samples=60;
uint8_t temp[samples], hum[samples];
bool online=false;

void label(int x, int y, int size, uint16_t color, const char *text) {
    lcd.setCursor(x,y);
    lcd.setTextSize(size);
    lcd.setTextColor(color,bg);
    lcd.print(text);
}

void begin(bool ap) {
    online=ap;
    lcd.initR(INITR_GREENTAB);
    lcd.setRotation(0);
    lcd.setSPISpeed(16000000);
    lcd.setTextWrap(false);
    lcd.fillScreen(bg);
    label(5,5,1,0xFFFF,"DHT11");
    label(5,21,1,orange,"TEMP / C");
    label(5,59,1,blue,"HUMIDITY / %");
    label(5,98,1,muted,"2 MIN");
    label(5,147,1,muted,ap?"http://192.168.4.1":"WiFi offline");
    label(5,34,2,muted,"Starting");
    memset(temp,255,sizeof(temp));
    memset(hum,255,sizeof(hum));
}

void curve(uint8_t *data, float value, int maximum, uint16_t color) {
    memmove(data,data+1,samples-1);
    data[samples-1]=isnan(value)?255:137-constrain(int(value*27/maximum+0.5f),0,27);
    for(int i=0;i<samples;i++){
        if(data[i]==255) continue;
        int x=5+i*2;
        if(i && data[i-1]!=255) lcd.drawLine(x-2,data[i-1],x,data[i],color);
        else lcd.drawPixel(x,data[i],color);
    }
}

void update(float t, float h) {
    char buf[22];
    bool ok=isfinite(t)&&isfinite(h);
    if(online) snprintf(buf,sizeof(buf),"WiFi %u",unsigned(WiFi.softAPgetStationNum()));
    else strcpy(buf,"AP OFF");
    label(81,5,1,online?0x67D4:0xF800,buf);
    if(ok) snprintf(buf,sizeof(buf),"%5.1f ",t);
    else strcpy(buf,"  --  ");
    label(5,32,3,orange,buf);
    if(ok) snprintf(buf,sizeof(buf),"%5.1f ",h);
    else strcpy(buf,"  --  ");
    label(5,70,3,blue,buf);
    label(53,98,1,ok?muted:0xF800,!ok?"CHECK D2   ":h<40?"DRY        ":h>60?"HUMID      ":"RH 40-60%  ");
    lcd.fillRect(4,109,120,30,bg);
    for(int y=110;y<=137;y+=9) lcd.drawFastHLine(4,y,120,0x19A6);
    curve(temp,ok?t:NAN,50,orange);
    curve(hum,ok?h:NAN,100,blue);
}
}
