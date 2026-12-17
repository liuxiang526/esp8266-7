#include <assert.h>
#include "../src/room_clock.h"

static void stamp(uint8_t *p, uint32_t ms) {
    for(int i=0;i<4;i++) p[8+i]=ms>>(24-8*i);
    p[12]=0;
    for(int i=0;i<12;i++) p[12]^=p[i];
}
int main(void) {
    RoomClock c={0};
    room_advance(&c,5000);
    assert(!c.valid);
    uint8_t p[]={0xaa,0x55,1,8,0,1,0,4,0,0,0,0,0};
    stamp(p,86399500);
    assert(room_sync(&c,p,UINT32_MAX-299));
    room_advance(&c,200);
    assert(c.valid && c.phase==0);
    room_advance(&c,90200);
    assert(c.phase==90000);
    stamp(p,86400000);
    assert(!room_sync(&c,p,90200));
    stamp(p,1000);
    p[12]^=1;
    assert(!room_sync(&c,p,90200) && c.phase==90000);
    stamp(p,1234);
    assert(room_sync(&c,p,90500) && c.phase==1234);
}
