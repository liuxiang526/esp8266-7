#pragma once
#include <stdint.h>
#include "glyphs.h"

// Each region is composited in a single 32-line tile before the SPI transfer.
enum { FACE_W=128, FACE_H=160, TILE_H=32, MISSING=-32768 };
static uint16_t tile[FACE_W*TILE_H];
#define RGB565(r,g,b) (((r)>>3)<<11 | ((g)>>2)<<5 | ((b)>>3))
static const uint16_t night=RGB565(7,15,29), warm=RGB565(44,31,36),
    cool=RGB565(11,40,54), ivory=RGB565(248,251,255), fog=RGB565(146,178,207),
    apricot=RGB565(255,168,93), aqua=RGB565(86,227,218);

static inline uint16_t mix_pixel(uint16_t bg,uint16_t fg,int a) {
    int r=((bg>>11)*(15-a)+(fg>>11)*a+7)/15;
    int g=(((bg>>5)&63)*(15-a)+((fg>>5)&63)*a+7)/15;
    int b=((bg&31)*(15-a)+(fg&31)*a+7)/15;
    return (uint16_t)(r<<11 | g<<5 | b);
}
static void glyph(int x,int y,int w,int h,const uint8_t *bits,uint16_t color) {
    for (int j=0;j<h;j++) for (int i=0;i<w;i+=2) {
        uint8_t pair=pgm_read_byte(bits+(j*w+i)/2);
        uint16_t *p=tile+(j+y)*FACE_W+x+i;
        p[0]=mix_pixel(p[0],color,pair>>4);
        p[1]=mix_pixel(p[1],color,pair&15);
    }
}
static void digit(int x,int val,uint16_t ink) {
    glyph(x,1,18,30,face_large+val*270,ink);
}
static void time_pair(int x,int val) {
    digit(x,val<0?10:val/10,ivory);
    digit(x+20,val<0?10:val%10,ivory);
}
static void clock_tile(int sec) {
    for(int i=0;i<FACE_W*TILE_H;i++) tile[i]=night;
    time_pair(8,sec<0?-1:sec/3600);
    glyph(48,1,8,30,face_colon,aqua);
    time_pair(58,sec<0?-1:sec/60%60);
    glyph(100,14,10,16,face_seconds+(sec<0?10:sec/10%6)*80,fog);
    glyph(111,14,10,16,face_seconds+(sec<0?10:sec%10)*80,fog);
}
// Rows start at y=49,104; 50 px each. Tint and symbol identify the quantity.
static void reading_tile(int is_rh,int tenths,int offset) {
    uint16_t surface=is_rh?cool:warm, ink=is_rh?aqua:apricot;
    for(int j=0;j<TILE_H;j++) {
        int y=j+offset;
        for(int x=0;x<FACE_W;x++) {
            int dx=x<15?15-x:x>112?x-112:0;
            int dy=y<10?10-y:y>39?y-39:0;
            int radius=dx*dx+dy*dy;
            int a=radius<=100?15:radius>=121?0:(121-radius)*15/21;
            tile[j*FACE_W+x]=mix_pixel(night,surface,a);
        }
    }
    if (offset!=9) return;
    glyph(10,0,22,32,is_rh?face_drop:face_heat,ink);
    if (is_rh) glyph(103,6,16,18,face_pct,ink);
    else glyph(102,6,18,18,face_deg,ink);
    if (tenths==MISSING) {
        digit(48,10,ink);
        digit(69,10,ink);
        return;
    }
    int n=tenths<0?-tenths:tenths;
    int whole=n/10;
    if (whole>=100 || (tenths<0 && whole>=10)) {
        glyph(34,4,14,24,face_compact+(tenths<0?10:whole/100)*168,ink);
        glyph(49,4,14,24,face_compact+(whole/10%10)*168,ink);
        glyph(64,4,14,24,face_compact+(whole%10)*168,ink);
        glyph(78,0,6,30,face_point,ink);
        glyph(85,4,14,24,face_compact+(n%10)*168,ink);
    } else {
        if (whole>=10 || tenths<0) digit(35,tenths<0?10:whole/10,ink);
        digit(55,whole%10,ink);
        glyph(74,1,6,30,face_point,ink);
        digit(81,n%10,ink);
    }
}
