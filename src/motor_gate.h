#pragma once
#include <stdint.h>

// No latched enable. A released stop button still requires a new command.
struct MotorGate {
    bool valid=false, request=false;
    uint32_t received=0;
    constexpr void revoke(uint32_t) {
        valid=request=false;
    }
    constexpr void receive(uint32_t t,int16_t temp,uint8_t mode=0,uint8_t start=18) {
        if (mode>2 || start<12 || start>35 || temp < -500 || temp > 1000) { revoke(t); return; }
        if (!valid || t-received>=4000u) request=false;
        received=t;
        valid=true;
        // Manual commands still need a fresh, valid room sample.
        if (mode) request=mode==2;
        else if (temp>=start*10) request=true;
        else if (temp<=(start-2)*10) request=false;
    }
    constexpr bool tick(uint32_t t,bool connected,bool stopPressed) {
        if (!connected || stopPressed || t-received>=4000u) revoke(t);
        return valid && request;
    }
};
