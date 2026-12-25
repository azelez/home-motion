// Settings kept on the device: its name, time zone and light schedule.
// Pure logic, no ESP-IDF, so it can be checked on a computer.
// The layout is sent over the network: keep it in step with app/protocol.py.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define SETTINGS_VERSION 1
#define MAX_RULES        16

typedef struct __attribute__((packed)) {
    uint8_t  days;       // bit 0 = Sunday ... bit 6 = Saturday
    uint16_t minute;     // minutes after midnight, local time
    uint8_t  on;         // 1 = switch on, 0 = switch off
} rule_t;

typedef struct __attribute__((packed)) {
    uint8_t version;
    char    name[40];    // UTF-8, zero terminated
    char    tz[48];      // POSIX time zone, e.g. "CET-1CEST,M3.5.0,M10.5.0/3"; empty = UTC
    uint8_t count;
    rule_t  rules[MAX_RULES];
} settings_t;
_Static_assert(sizeof(settings_t) == 154, "wire format changed: update app/protocol.py");

bool settings_valid(const settings_t *s);
// What the schedule asks for at this minute: 1 on, 0 off, -1 nothing. A later rule wins.
int schedule_action(const settings_t *s, int weekday, int minute);
