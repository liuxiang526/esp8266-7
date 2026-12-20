#pragma once
#include <sqlite3.h>

static sqlite3 *db;

static void storage_open(const char *path) {
    const char *schema =
        "PRAGMA journal_mode=WAL;"
        "CREATE TABLE IF NOT EXISTS readings("
        " node INTEGER, ts INTEGER, temp INTEGER, rh INTEGER);"
        "CREATE INDEX IF NOT EXISTS samples ON readings(node,ts);"
        "CREATE TABLE IF NOT EXISTS devices("
        " node INTEGER PRIMARY KEY, seen INTEGER, state TEXT);"
        "CREATE TABLE IF NOT EXISTS relay(id INTEGER PRIMARY KEY,fan INTEGER,start INTEGER,lamp INTEGER,sleep INTEGER,deadline INTEGER);"
        "CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY,ts INTEGER,a INTEGER,b INTEGER,c INTEGER);"
        "DELETE FROM feedback;DELETE FROM relay;"
        "UPDATE devices SET state='offline';";
    if (sqlite3_open(path,&db)!=SQLITE_OK ||
        sqlite3_exec(db,schema,NULL,NULL,NULL)!=SQLITE_OK) {
        fprintf(stderr,"Storage: %s\n",sqlite3_errmsg(db));
        exit(1);
    }
    sqlite3_busy_timeout(db,250);
    if (sqlite3_table_column_metadata(db,NULL,"readings","light",NULL,NULL,NULL,NULL,NULL)!=SQLITE_OK &&
        sqlite3_exec(db,"ALTER TABLE readings ADD COLUMN light INTEGER",NULL,NULL,NULL)!=SQLITE_OK) {
        fprintf(stderr,"Light column: %s\n",sqlite3_errmsg(db));
        exit(1);
    }
}

// Only live sessions opt in. Units are tenths, timestamps are UTC Unix seconds.
static void record(int node, const char *state, int temp, int rh, int light) {
    if (!db || (node!=1 && node!=2)) return;
    char sql[512];
    sqlite3_snprintf(sizeof(sql),sql,
        "INSERT INTO devices VALUES(%d,CAST(strftime('%%s','now') AS INTEGER),%Q) "
        "ON CONFLICT(node) DO UPDATE SET seen=excluded.seen,state=excluded.state;",
        node,state);
    bool complete=!strcmp(state,"ok");
    if (complete || light>=0) {
        char transaction[768];
        char climate[48]="NULL,NULL";
        if (complete) sqlite3_snprintf(sizeof(climate),climate,"%d,%d",temp,rh);
        sqlite3_snprintf(sizeof(transaction),transaction,
            "BEGIN;%s INSERT INTO readings(node,ts,temp,rh,light) "
            "VALUES(%d,CAST(strftime('%%s','now') AS INTEGER),%s,NULLIF(%d,-1));COMMIT;",
            sql,node,climate,light);
        if (sqlite3_exec(db,transaction,NULL,NULL,NULL)==SQLITE_OK) return;
        fprintf(stderr,"Sample write: %s\n",sqlite3_errmsg(db));
        sqlite3_exec(db,"ROLLBACK",NULL,NULL,NULL);
    } else if (sqlite3_exec(db,sql,NULL,NULL,NULL)!=SQLITE_OK) {
        fprintf(stderr,"Device state: %s\n",sqlite3_errmsg(db));
    }
}
