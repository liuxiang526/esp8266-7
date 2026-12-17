#pragma once
#include <Adafruit_GFX.h>
#include <Adafruit_ST7735.h>
#include "face.h"
#include "room_clock.h"

namespace panel {
Adafruit_ST7735 lcd(D8, D1, D0); // SCK D5, MOSI D7.
static int previousSecond=-1, previous[2]={MISSING,MISSING};

// Reset the write window on each scanline to prevent cumulative row skew.
static void paintRows(int y, int count) {
    lcd.startWrite();
    for (int row=0;row<count;++row) {
        lcd.setAddrWindow(0,y+row,FACE_W,1);
        lcd.writePixels(tile+row*FACE_W,FACE_W);
    }
    lcd.endWrite();
}

void begin() {
    lcd.initR(INITR_BLACKTAB);
    lcd.setRotation(0);
    lcd.setSPISpeed(8000000);
    lcd.fillScreen(night);
    clock_tile(-1);
    paintRows(9,TILE_H);
    for (int row=0;row<2;row++) {
        int y=49+55*row;
        reading_tile(row,MISSING,0);
        paintRows(y,9);
        reading_tile(row,MISSING,9);
        paintRows(y+9,TILE_H);
        reading_tile(row,MISSING,41);
        paintRows(y+41,9);
    }
}

void tick(RoomClock &clock) {
    room_advance(&clock,millis());
    if (!clock.valid) return;
    int sec=clock.phase/1000;
    if (sec==previousSecond) return;
    clock_tile(sec);
    if (previousSecond<0 || sec/60!=previousSecond/60) {
        paintRows(9,TILE_H);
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
        paintRows(58+row*55,TILE_H);
    }
}
}
