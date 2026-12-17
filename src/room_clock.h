#pragma once
#include <stdint.h>
#include <stdbool.h>

// Milliseconds since local midnight. Poll regularly so unsigned millis() rollover is safe.
typedef struct {
    uint32_t last, phase;
    bool valid;
} RoomClock;

static inline void room_advance(RoomClock *c, uint32_t stamp) {
    uint32_t elapsed = stamp - c->last;
    c->last = stamp;
    c->phase = (c->phase + elapsed % 86400000u) % 86400000u;
}

static inline bool room_sync(RoomClock *c, const uint8_t *p, uint32_t stamp) {
    uint8_t sum = 0;
    for (int i = 0; i < 13; i++) sum ^= p[i];
    if (sum || p[0]!=0xaa || p[1]!=0x55 || p[2]!=1 || p[3]!=8 ||
        p[4]!=0 || p[5]!=1 || p[6]!=0 || p[7]!=4) return false;
    uint32_t ms = ((uint32_t)p[8]<<24) | ((uint32_t)p[9]<<16) |
                  ((uint32_t)p[10]<<8) | p[11];
    if (ms >= 86400000u) return false;
    c->phase = ms;
    c->last = stamp;
    c->valid = true;
    return true;
}
