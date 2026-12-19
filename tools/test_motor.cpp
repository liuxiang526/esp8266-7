#include "../src/motor_gate.h"
#define CHECK(condition) do { if (!(condition)) return false; } while (0)
constexpr bool testGate() {
    MotorGate g;
    for (unsigned t=0;t<=5000;t+=1000) {
        g.receive(t,1);
        CHECK(!g.tick(t,true,true)); // held at startup
    }
    CHECK(!g.tick(5300,true,false));
    CHECK(!g.tick(5400,true,true));
    g.receive(8100,1);
    CHECK(g.tick(8500,true,false));
    g.receive(8600,0);
    CHECK(!g.tick(8600,true,false) && g.armed);
    g.receive(8700,1);
    CHECK(g.tick(8700,true,false));
    CHECK(!g.tick(8800,true,true) && !g.armed);
    g.armed=true;
    CHECK(!g.tick(9000,false,false) && !g.armed);
    g.receive(9100,1);
    g.armed=true;
    CHECK(!g.tick(13100,true,false) && !g.armed);
    g.receive(13200,1);
    g.armed=true;
    g.receive(13300,2);
    CHECK(!g.tick(13300,true,false) && !g.armed);
    return true;
}
static_assert(testGate(), "motor interlock failed");
