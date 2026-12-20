#pragma once
#include <stdint.h>

// No latched enable. A released stop button still requires a new command.
struct MotorGate {
    bool valid=false, request=false;
    uint32_t received=0;
    constexpr void revoke(uint32_t) {
        valid=request=false;
    }
    constexpr void receive(uint32_t t,uint8_t state) {
        if (state>1) { revoke(t); return; }
        received=t;
        valid=true;
        request=state==1;
    }
    constexpr bool tick(uint32_t t,bool connected,bool stopPressed) {
        if (!connected || stopPressed || t-received>=4000u) revoke(t);
        return valid && request;
    }
};
