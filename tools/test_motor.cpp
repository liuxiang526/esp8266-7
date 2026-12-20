#include "../src/motor_gate.h"
#define CHECK(condition) do { if (!(condition)) return false; } while (0)
constexpr bool testGate() {
    MotorGate g;
    CHECK(!g.tick(0,true,false));
    g.receive(1,179);
    CHECK(!g.tick(1,true,false));
    g.receive(2,180);
    CHECK(g.tick(2,true,false));
    g.receive(3,161);
    CHECK(g.tick(3,true,false));
    g.receive(4,160);
    CHECK(!g.tick(4,true,false));
    g.receive(10,180);
    CHECK(g.tick(10,true,false));
    CHECK(!g.tick(11,true,true));
    CHECK(!g.tick(12,true,false));
    g.receive(20,180);
    CHECK(!g.tick(21,false,false));
    CHECK(!g.tick(22,true,false));
    g.receive(23,160);
    CHECK(!g.tick(24,true,false) && g.valid);
    g.receive(25,180);
    g.receive(26,32767);
    CHECK(!g.tick(27,true,false));
    g.receive(0xffffff00u,180);
    CHECK(g.tick(3743,true,false));
    CHECK(!g.tick(3744,true,false) && !g.valid);
    g.receive(4000,140,2,18);
    CHECK(g.tick(4001,true,false));
    CHECK(!g.tick(4002,true,true));
    g.receive(4100,260,1,18);
    CHECK(!g.tick(4100,true,false));
    g.receive(4200,200,0,21);
    CHECK(!g.request);
    g.receive(4300,210,0,21);
    CHECK(g.request);
    g.receive(4400,190,0,21);
    CHECK(!g.request);
    g.receive(4500,32767,2,18);
    CHECK(!g.valid);
    g.receive(4600,200,2,11);
    CHECK(!g.valid);
    g.receive(4700,200,3,20);
    CHECK(!g.valid);
    return true;
}
static_assert(testGate(), "motor control failed");
