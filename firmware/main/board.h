// Adaptation layer: what features may ask of any board. Missing hardware is handled here,
// so features need no #ifdefs and no pin numbers.
#pragma once
#include <stdbool.h>

const char *board_name(void);
bool board_init(bool relay_on);

bool board_has_relay(void);
bool board_has_temperature(void);

void board_relay_set(bool on);
void board_relay_hold(void);
bool board_switch_read(void);              // false if there is no switch
bool board_button_read(void);              // false if there is no button
void board_led_set(bool on);
bool board_temperature_read(float *celsius);
float board_hot_c(void);
float board_cool_c(void);
