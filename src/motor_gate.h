#pragma once
#include <stdint.h>

// No latched enable. A released stop button still requires a new command.
struct MotorGate {
    bool valid=false, request=false;
    uint32_t received=0;
    constexpr void revoke(uint32_t) {
        valid=request=false;
    }
    constexpr void receive(uint32_t t,int16_t temp) {
        if (temp < -500 || temp > 1000) { revoke(t); return; }
        if (!valid || t-received>=4000u) request=false;
        received=t;
        valid=true;
        if (temp>=180) request=true;
        else if (temp<=160) request=false;
    }
    constexpr bool tick(uint32_t t,bool connected,bool stopPressed) {
        if (!connected || stopPressed || t-received>=4000u) revoke(t);
        return valid && request;
    }
};
