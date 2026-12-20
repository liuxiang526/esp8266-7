#include "../src/motor_gate.h"
#define CHECK(condition) do { if (!(condition)) return false; } while (0)
constexpr bool testGate() {
    MotorGate g;
    CHECK(!g.tick(0,true,false));
    g.receive(10,1);
    CHECK(g.tick(10,true,false));
    CHECK(!g.tick(11,true,true));
    CHECK(!g.tick(12,true,false));
    g.receive(20,1);
    CHECK(!g.tick(21,false,false));
    CHECK(!g.tick(22,true,false));
    g.receive(23,0);
    CHECK(!g.tick(24,true,false) && g.valid);
    g.receive(25,1);
    g.receive(26,2);
    CHECK(!g.tick(27,true,false));
    g.receive(0xffffff00u,1);
    CHECK(g.tick(3743,true,false));
    CHECK(!g.tick(3744,true,false) && !g.valid);
    return true;
}
static_assert(testGate(), "motor control failed");
