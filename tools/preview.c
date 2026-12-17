#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define PROGMEM
#define pgm_read_byte(addr) (*(addr))
#include "../src/face.h"
static uint16_t pixels[FACE_H*FACE_W];

static void paint(int y,int rows) {
    memcpy(pixels+y*FACE_W,tile,rows*FACE_W*sizeof(uint16_t));
}
int main(int argc,char **argv) {
    if(argc!=4) return 1;
    for(int i=0;i<FACE_W*FACE_H;i++) pixels[i]=night;
    clock_tile(atoi(argv[1]));
    paint(9,32);
    for (int row=0;row<2;row++) {
        int y=49+55*row, val=atoi(argv[2+row]);
        reading_tile(row,val,0);paint(y,9);
        reading_tile(row,val,9);paint(y+9,32);
        reading_tile(row,val,41);paint(y+41,9);
    }
    for(int i=0;i<FACE_W*FACE_H;i++) {
        int c=pixels[i];
        putchar((c>>11)*255/31);
        putchar((c>>5&63)*255/63);
        putchar((c&31)*255/31);
    }
}
