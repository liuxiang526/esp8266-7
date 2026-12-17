#pragma once
#include <Adafruit_GFX.h>
#include <Adafruit_ST7735.h>
#include "face.h"
#include "room_clock.h"

namespace panel {
Adafruit_ST7735 lcd(D8, D1, D0); // SCK D5, MOSI D7.
static int previousSecond=-1, previous[2]={MISSING,MISSING};

void begin() {
    lcd.initR(INITR_GREENTAB);
    lcd.setRotation(0);
    lcd.setSPISpeed(16000000);
    lcd.fillScreen(night);
    clock_tile(-1);
    lcd.drawRGBBitmap(0,9,tile,FACE_W,TILE_H);
    for (int row=0;row<2;row++) {
        int y=49+55*row;
        reading_tile(row,MISSING,0);
        lcd.drawRGBBitmap(0,y,tile,FACE_W,9);
        reading_tile(row,MISSING,9);
        lcd.drawRGBBitmap(0,y+9,tile,FACE_W,TILE_H);
        reading_tile(row,MISSING,41);
        lcd.drawRGBBitmap(0,y+41,tile,FACE_W,9);
    }
}

void tick(RoomClock &clock) {
    room_advance(&clock,millis());
    if (!clock.valid) return;
    int sec=clock.phase/1000;
    if (sec==previousSecond) return;
    clock_tile(sec);
    if (previousSecond<0 || sec/60!=previousSecond/60) {
        lcd.drawRGBBitmap(0,9,tile,FACE_W,TILE_H);
    } else {
        lcd.startWrite();
        lcd.setAddrWindow(100,23,21,16);
        for (int y=14;y<30;y++) lcd.writePixels(tile+y*FACE_W+100,21);
        lcd.endWrite();
    }
    previousSecond=sec;
}

void update(float t,float h) {
    const int values[2]={
        isfinite(t) && t>=-99 && t<=99 ? int(lroundf(t*10)) : MISSING,
        isfinite(h) && h>=0 && h<=100 ? int(lroundf(h*10)) : MISSING
    };
    for (int row=0;row<2;row++) {
        if (previous[row]==values[row]) continue;
        previous[row]=values[row];
        reading_tile(row,values[row],9);
        lcd.drawRGBBitmap(0,58+row*55,tile,FACE_W,TILE_H);
    }
}
}
