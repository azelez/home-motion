// Stores the device's settings in flash, keeps its clock, and runs the light schedule,
// so the schedule works without the Mac. Messages are carried by signed commands in motion_node.c.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#include "schedule.h"

typedef struct __attribute__((packed)) {
    uint32_t   unix_time;   // the sender's clock; sets the device's clock if it is unset or wrong
    settings_t settings;
} settings_msg_t;
_Static_assert(sizeof(settings_msg_t) == 158, "wire format changed: update app/protocol.py");

void settings_start(void);   // after NVS is ready: load, then run the schedule
void clock_start(void);      // after Wi-Fi starts: get the time from the internet
bool settings_write(const settings_msg_t *msg);
void settings_read(settings_msg_t *msg);   // unix_time = 0 if the clock isn't set
void settings_name(char name[40]);
