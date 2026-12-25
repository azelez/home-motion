// Board support package (BSP): the only contract between this firmware and real hardware.
// Each folder in firmware/boards/ provides one `board_bsp`. Leave out (NULL) what a board lacks.
// Features never use this directly; they go through board.h.
#pragma once
#include <stdbool.h>

typedef struct {
    // Set up the pins. The relay must go straight to relay_on, without a glitch. False = failed.
    bool (*init)(bool relay_on);

    void (*relay_set)(bool on);
    bool (*switch_read)(void);              // wall switch: true = closed
    bool (*button_read)(void);              // button on the device: true = pressed
    void (*led_set)(bool on);
    bool (*temperature_read)(float *celsius);   // false = the reading can't be trusted
    void (*relay_hold)(void);               // freeze the relay pin so a restart doesn't flick the light

    float hot_c;                            // switch off at this temperature...
    float cool_c;                           // ...and allow switching on again below this one
} bsp_t;

extern const bsp_t board_bsp;
