#pragma once
#include <stdint.h>

// A fresh lease and a full press/release after boot are both required.
struct MotorGate {
    bool armed=false, request=false, valid=false;
    bool ready=false, holding=false;
    uint32_t received=0, pressed=0, released=0;
    constexpr void lock(uint32_t t) {
        armed=holding=ready=false;
        released=t;
    }
    constexpr void revoke(uint32_t t) {
        valid=request=false;
        lock(t);
    }
    constexpr void receive(uint32_t t,uint8_t state) {
        if (state>1) { revoke(t); return; }
        if (!valid || t-received>=4000) lock(t);
        received=t;
        valid=true;
        request=state==1;
    }
    constexpr bool tick(uint32_t t,bool connected,bool down) {
        if (!connected || !valid || t-received>=4000) revoke(t);
        else if (down) {
            released=t;
            if (armed) lock(t);
            else if (ready && !holding) { holding=true; pressed=t; }
        } else if (holding) {
            armed=t-pressed>=3000 && t-pressed<10000;
            ready=holding=false;
            released=t;
        } else if (t-released>=150) ready=true;
        return armed && request;
    }
};
