#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>
#include "storage.h"

enum { REG=1, DATA, HEART, CONTROL, ACK, SENSOR_ERROR, CLOCK_REQUEST, CLOCK_REPLY, LIGHT, LIGHT_ACK, NIGHT, MOTOR, MOTOR_ACK, ROOM_TEMP, FAN_POLICY };
enum { LIMIT=64, TIMEOUT=15, HEADER=8, PAYLOAD=512 };
typedef struct {
    int fd, id;
    time_t seen;
    size_t used;
    uint8_t buf[1024];
    bool sample;
    int temp, rh, led, light;
    bool remote_fan, local_fan, motor_capable, lighting, daylight, fan_request, fan_init;
    time_t sampled, sent;
    int target;
} Client;
static Client clients[LIMIT];
static int ep;
static bool running=true;

static void fail(const char *msg) { perror(msg); exit(1); }
static time_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) fail("clock");
    return ts.tv_sec;
}
static void watch(int fd, int key) {
    struct epoll_event ev={.events=EPOLLIN, .data.u32=(uint32_t)key};
    if (epoll_ctl(ep,EPOLL_CTL_ADD,fd,&ev)) fail("epoll_ctl");
}
static int u16(const uint8_t *p) { return p[0]*256+p[1]; }
static uint8_t check(const uint8_t *p, size_t n) {
    uint8_t sum=0;
    while (n--) sum ^= *p++;
    return sum;
}
// ESP001 wall time. Heartbeat deadlines continue to use CLOCK_MONOTONIC.
static bool send_clock(int fd) {
    struct timespec ts;
    if (clock_gettime(CLOCK_REALTIME,&ts)) return false;
    uint32_t ms=(uint32_t)((ts.tv_sec+8*3600)%86400)*1000u+(uint32_t)(ts.tv_nsec/1000000);
    uint8_t frame[]={0xaa,0x55,1,CLOCK_REPLY,0,1,0,4,ms>>24,ms>>16,ms>>8,ms,0};
    frame[12]=check(frame,12);
    return send(fd,frame,sizeof(frame),MSG_NOSIGNAL)==sizeof(frame);
}

static Client *lookup(int id) {
    for (int i=0;i<LIMIT;i++)
        if (clients[i].fd>=0 && clients[i].id==id) return &clients[i];
    return NULL;
}
// Each output group has its own timestamp, so a lamp ACK cannot keep a stale fan online.
static void feedback(int id,int a,int b,int c) {
    if (!db) return;
    char sql[160];
    sqlite3_snprintf(sizeof(sql),sql,
        "INSERT OR REPLACE INTO feedback VALUES(%d,unixepoch(),%d,%d,%d)",id,a,b,c);
    if (sqlite3_exec(db,sql,NULL,NULL,NULL)!=SQLITE_OK) puts("Feedback write failed");
}
typedef struct { int fan,start,lamp,sleep; } Policy;
static Policy policy;
static void load_policy(void) {
    policy=(Policy){0,18,-1,0};
    if (!db) return;
    sqlite3_stmt *stmt=NULL;
    if (sqlite3_prepare_v2(db,"SELECT CASE WHEN fan=2 AND deadline<=unixepoch() THEN 1 ELSE fan END,"
        "start,lamp,sleep FROM relay WHERE id=1",-1,&stmt,NULL)==SQLITE_OK &&
        sqlite3_step(stmt)==SQLITE_ROW) {
        policy=(Policy){sqlite3_column_int(stmt,0),sqlite3_column_int(stmt,1),
                        sqlite3_column_int(stmt,2),sqlite3_column_int(stmt,3)};
    }
    sqlite3_finalize(stmt);
}
static void drop(Client *c, const char *why) {
    printf("OFFLINE ESP%03d %s\n",c->id,why);
    if (c->id) record(c->id,"offline",0,0,-1);
    if (db && c->id==3) sqlite3_exec(db,"DELETE FROM feedback",NULL,NULL,NULL);
    close(c->fd);
    c->fd=-1;
}
static bool handle(Client *c, const uint8_t *p, int n) {
    int type=p[3], id=u16(p+4);
    if (!c->id) {
        if (type!=REG || !id || id>3 || n || lookup(id)) return false;
        c->id=id;
        record(id,"waiting",0,0,-1);
        printf("ONLINE ESP%03d\n",id);
        return true;
    }
    if (id!=c->id) return false;
    switch (type) {
    case CLOCK_REQUEST:
        return id==1 && !n && send_clock(c->fd);
    case HEART:
        if (n) return false;
        c->seen=now();
        break;
    case DATA:
        if (id==3 || (n!=4 && !(id==2 && n==5 && p[12]<=100)) || u16(p+10)>1000) return false;
        c->temp=(int16_t)u16(p+8);
        c->rh=u16(p+10);
        if (c->temp < -500 || c->temp > 1000) return false;
        c->light=n==5 ? p[12] : -1;
        c->sampled=now();
        c->sample=true;
        record(id,"ok",c->temp,c->rh,n==5 ? p[12] : -1);
        printf("DATA ESP%03d %.1f C %.1f %%\n",id,c->temp/10.,c->rh/10.);
        break;
    case SENSOR_ERROR:
        if (id==3 || (n && !(id==2 && n==1 && p[8]<=100))) return false;
        c->light=n ? p[8] : -1;
        c->sampled=now();
        c->sample=false;
        record(id,"error",0,0,n ? p[8] : -1);
        printf("SENSOR_ERROR ESP%03d check D2, VCC, GND\n",id);
        break;
    case MOTOR_ACK:
        if (id!=3 || !c->motor_capable || n!=(c->remote_fan?3:1) || p[8]>2) return false;
        if (c->remote_fan && (p[9]>2 || p[10]<12 || p[10]>35)) return false;
        feedback(2,p[8],c->remote_fan?p[9]:-1,c->remote_fan?p[10]:18);
        printf("IN4 ESP003 %s\n",p[8]==2?"ON":p[8]?"OFF":"INHIBITED");
        break;
    case LIGHT_ACK:
        if (id!=3) return false;
        if (n==1 && p[8]<=3 && !c->lighting) {
            c->remote_fan=p[8]==3;
            c->local_fan=p[8]>=2;
            c->motor_capable=p[8]!=0;
            c->lighting=true;
            c->target=-1;
            break;
        }
        if (!c->lighting || n!=3 || p[8]>100 || p[9]>1 || p[10]>1) return false;
        feedback(1,p[8],p[9],p[10]);
        printf("ACK ESP003 A=%u C=%u B=%u\n",p[8],p[9],p[10]);
        break;
    case ACK:
        if (id!=3 || n!=1 || p[8]>1) return false;
        c->led=p[8];
        printf("ACK ESP003 LED %s\n",c->led?"ON":"OFF");
        break;
    default: return false;
    }
    return true;
}
// LT mode: one bounded read per event, keeping incomplete bytes for next time.
static void receive(Client *c) {
    if (c->fd<0) return;
    ssize_t n=recv(c->fd,c->buf+c->used,sizeof(c->buf)-c->used,0);
    if (n<0 && (errno==EAGAIN || errno==EINTR)) return;
    if (n<=0) { drop(c,"disconnected"); return; }
    c->used+=(size_t)n;
    size_t pos=0;
    while (c->used-pos>=HEADER) {
        uint8_t *p=c->buf+pos;
        int len=u16(p+6);
        if (u16(p)!=0xaa55 || p[2]!=1 || len>PAYLOAD) { pos++; continue; }
        size_t total=HEADER+len+1;
        if (c->used-pos<total) break;
        if (check(p,total)) { pos++; continue; }
        if (!handle(c,p,len)) { drop(c,"invalid frame or duplicate ID"); return; }
        pos+=total;
    }
    c->used-=pos;
    memmove(c->buf,c->buf+pos,c->used);
}
static void command(const char *s) {
    if (!strcmp(s,"quit")) { running=false; return; }
    if (!strcmp(s,"list")) {
        int count=0;
        for (int i=0;i<LIMIT;i++) {
            Client *c=&clients[i];
            if (c->fd<0 || !c->id) continue;
            count++;
            printf("ESP%03d heartbeat=%lds",c->id,(long)(now()-c->seen));
            if (c->sample) printf(" %.1f C %.1f %%",c->temp/10.,c->rh/10.);
            if (c->id==3) printf(" LED=%s",c->led<0?"?":c->led?"ON":"OFF");
            puts("");
        }
        printf("TOTAL %d\n",count);
        return;
    }
    if (strcmp(s,"on") && strcmp(s,"off")) {
        puts("Commands: list | on | off | quit");
        return;
    }
    Client *c=lookup(3);
    if (!c) { puts("ESP003 unavailable"); return; }
    uint8_t frame[]={0xaa,0x55,1,CONTROL,0,3,0,1,!strcmp(s,"on"),0};
    frame[9]=check(frame,9);
    // Never leave a partial control frame on a live stream.
    if (send(c->fd,frame,sizeof(frame),MSG_NOSIGNAL)!=sizeof(frame))
        drop(c,"control write failed");
    else printf("SENT ESP003 LED %s\n",frame[8]?"ON":"OFF");
}
// Tenths of a degree. CONTROL drives only the onboard LED. MOTOR requires a physical enable.
enum { FAN_ON_TENTHS=180, FAN_OFF_TENTHS=160 };
static bool fan_demand(bool previous, int temp, bool valid) {
    if (!valid) return false;
    if (temp>=FAN_ON_TENTHS) return true;
    if (temp<=FAN_OFF_TENTHS) return false;
    return previous;
}

static bool bench_pending;
static void fan_tick(void) {
    Client *out=lookup(3), *room=lookup(1);
    if (!out || !out->lighting || (!db && !bench_pending)) return;
    if (out->local_fan) {
        // Capability 3 adds an explicit mode and start temperature to the real sample.
        if (!db) return;
        bool fresh=room && room->sample && now()-room->sampled<TIMEOUT;
        uint16_t raw=fresh ? (uint16_t)room->temp : 0x7fff;
        if (out->remote_fan) {
            uint8_t packet[]={0xaa,0x55,1,FAN_POLICY,0,3,0,4,raw>>8,raw&255,policy.fan,policy.start,0};
            packet[12]=check(packet,12);
            if (send(out->fd,packet,sizeof(packet),MSG_NOSIGNAL)!=sizeof(packet))
                drop(out,"fan policy failed");
            return;
        }
        uint8_t msg[]={0xaa,0x55,1,ROOM_TEMP,0,3,0,2,raw>>8,raw&255,0};
        msg[10]=check(msg,10);
        if (send(out->fd,msg,sizeof(msg),MSG_NOSIGNAL)!=sizeof(msg))
            drop(out,"temperature relay failed");
        return;
    }
    // Legacy firmware only.
    if (bench_pending) {
        // Explicit single-shot commissioning sequence, never stored in readings.
        static const int steps[]={150,FAN_ON_TENTHS,170,FAN_OFF_TENTHS};
        static unsigned index;
        if (index<sizeof(steps)/sizeof(*steps)) {
            int value=steps[index++];
            out->fan_request=fan_demand(out->fan_request,value,true);
            printf("BENCH LED ONLY %.1f C demand=%d\n",value/10.,out->fan_request);
            command(out->fan_request?"on":"off");
            return;
        }
        bench_pending=false;
        out->fan_request=false;
        out->fan_init=false;
    }
    bool fresh=room && room->sample && now()-room->sampled<TIMEOUT;
    bool demand=fan_demand(out->fan_request,fresh?room->temp:0,fresh);
    if (out->motor_capable && db) {
        // The bench path above never issues motor frames. 2 revokes permission.
        uint8_t msg[]={0xaa,0x55,1,MOTOR,0,3,0,1,fresh?demand:2,0};
        msg[9]=check(msg,9);
        if (send(out->fd,msg,sizeof(msg),MSG_NOSIGNAL)!=sizeof(msg)) {
            drop(out,"motor write failed");
            return;
        }
    }
    if (!out->fan_init || demand!=out->fan_request || out->led!=(int)demand) {
        out->fan_request=demand;
        out->fan_init=true;
        printf("FAN PREVIEW ESP001 valid=%d demand=%d\n",fresh,demand);
        command(demand?"on":"off");
    }
}
// Use the same alarm state as the WSL dashboard, without duplicating thresholds.
static bool local_alarm(void) {
    if (!db) return false;
    sqlite3_stmt *stmt=NULL;
    const char *sql="SELECT 1 FROM alarms WHERE ended IS NULL LIMIT 1";
    if (sqlite3_prepare_v2(db,sql,-1,&stmt,NULL)!=SQLITE_OK) return false;
    bool active=sqlite3_step(stmt)==SQLITE_ROW;
    sqlite3_finalize(stmt);
    return active;
}
// Send a fresh target every two seconds, even when brightness is unchanged.
static void lighting_tick(void) {
    Client *out=lookup(3), *sensor=lookup(2), *room=lookup(1);
    time_t t=now();
    if (!out || !out->lighting || (out->sent && t-out->sent<2)) return;
    bool fresh=sensor && sensor->sampled && t-sensor->sampled<TIMEOUT && sensor->light>=0;
    bool fault=!fresh || !sensor->sample || !room || !room->sample || t-room->sampled>=TIMEOUT || local_alarm();
    // Hysteresis keeps the lamp off while bright readings fluctuate.
    if (!fresh || sensor->light<=80) out->daylight=false;
    else if (sensor->light>=85) out->daylight=true;
    int desired=fresh && !out->daylight ? 100-sensor->light : 0;
    if (!fresh || out->target<0) out->target=desired;
    int delta=desired-out->target;
    if (abs(delta)>2 || desired==0 || desired==100)
        out->target+=delta>20 ? 20 : delta< -20 ? -20 : delta;
    int hour=(time(NULL)/3600+8)%24;
    bool night=fresh && sensor->light<15 && (hour>=22 || hour<6);
    if (policy.lamp>=0) out->target=policy.lamp;
    if (policy.sleep) { out->target=0; night=fresh && sensor->light<15; }
    uint8_t msg[]={0xaa,0x55,1,night?NIGHT:LIGHT,0,3,0,1,out->target|(fault?128:0),0};
    msg[9]=check(msg,9);
    if (send(out->fd,msg,sizeof(msg),MSG_NOSIGNAL)!=sizeof(msg)) {
        drop(out,"lighting write failed");
        return;
    }
    out->sent=t;
}
static void console(void) {
    static char line[64];
    static size_t used;
    char buf[256];
    ssize_t n=read(0,buf,sizeof(buf));
    if (n<=0) { epoll_ctl(ep,EPOLL_CTL_DEL,0,NULL); return; }
    for (ssize_t i=0;i<n;i++) {
        if (buf[i]=='\n') {
            if (used<sizeof(line)) { line[used]=0; command(line); }
            used=0;
        } else if (buf[i]!='\r' && used<sizeof(line)) line[used++]=buf[i];
    }
}
int main(int argc, char **argv) {
    setbuf(stdout,NULL);
    const char *bench=getenv("ESP_LED_BENCH");
    bench_pending=bench && !strcmp(bench,"1");
    const char *addr=argc>1?argv[1]:"127.0.0.1";
    char *end;
    long port=strtol(argc>2?argv[2]:"8000",&end,10);
    struct sockaddr_in a={.sin_family=AF_INET};
    if (argc>4 || *end || port<0 || port>65535 || inet_pton(AF_INET,addr,&a.sin_addr)!=1)
        return fprintf(stderr,"usage: gateway [IPv4 [port [database]]]\n"),2;
    a.sin_port=htons(port);
    int sock=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK,0);
    int one=1;
    if (sock<0 || setsockopt(sock,SOL_SOCKET,SO_REUSEADDR,&one,sizeof(one)) ||
        bind(sock,(struct sockaddr *)&a,sizeof(a)) || listen(sock,LIMIT)) fail("listen");
    socklen_t size=sizeof(a);
    if (getsockname(sock,(struct sockaddr *)&a,&size)) fail("getsockname");
    if (argc==4) storage_open(argv[3]);
    ep=epoll_create1(0);
    int timer=timerfd_create(CLOCK_MONOTONIC,TFD_NONBLOCK);
    struct itimerspec tick={.it_interval={1,0},.it_value={1,0}};
    if (ep<0 || timer<0 || timerfd_settime(timer,0,&tick,NULL)) fail("init");
    for (int i=0;i<LIMIT;i++) clients[i].fd=-1;
    watch(sock,LIMIT);
    watch(timer,LIMIT+1);
    struct epoll_event input={.events=EPOLLIN,.data.u32=LIMIT+2};
    if (epoll_ctl(ep,EPOLL_CTL_ADD,0,&input) && errno!=EPERM) fail("stdin");
    printf("LISTEN %s:%d\nCommands: list | on | off | quit\n",addr,ntohs(a.sin_port));
    while (running) {
        struct epoll_event events[LIMIT+3];
        int n=epoll_wait(ep,events,LIMIT+3,-1);
        if (n<0 && errno!=EINTR) fail("epoll_wait");
        bool pending=false;
        for (int i=0;i<n;i++) {
            int key=events[i].data.u32;
            if (key<LIMIT) receive(&clients[key]);
            else if (key==LIMIT) pending=true;
            else if (key==LIMIT+2) console();
            else {
                uint64_t ticks;
                if (read(timer,&ticks,sizeof(ticks))<0) continue;
                for (int j=0;j<LIMIT;j++)
                    if (clients[j].fd>=0 && now()-clients[j].seen>=TIMEOUT)
                        drop(&clients[j],"heartbeat timeout");
                load_policy();
                lighting_tick();
                fan_tick();
            }
        }
        // Do not recycle a slot until all events in the batch have been handled.
        if (pending && running) {
            int fd=accept4(sock,NULL,NULL,SOCK_NONBLOCK);
            if (fd<0) { if(errno!=EAGAIN && errno!=EINTR) perror("accept"); continue; }
            int j=0;
            while (j<LIMIT && clients[j].fd>=0) j++;
            if (j==LIMIT) { close(fd); continue; }
            clients[j]=(Client){.fd=fd,.led=-1,.seen=now()};
            watch(fd,j);
        }
    }
    for (int i=0;i<LIMIT;i++) if (clients[i].fd>=0) close(clients[i].fd);
    if (db) sqlite3_close(db);
    close(timer); close(sock); close(ep);
    return 0;
}
