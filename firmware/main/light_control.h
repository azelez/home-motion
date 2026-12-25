// The light: relay, wall switch, device button and remote requests.
// Knows nothing about pins, Wi-Fi or the operating system.
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    SWITCH_ROCKER,      // a normal wall switch: every flip changes the light
    SWITCH_MOMENTARY,   // a push button: every press changes the light
} switch_type_t;

void light_init(bool on, switch_type_t type);
void light_step(uint32_t now_ms, bool blocked);   // call every few ms; blocked forces it off
bool light_request(bool on);                      // from any task; false if it can't be done
bool light_is_on(void);
