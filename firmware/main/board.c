#include "board.h"
#include "bsp.h"

const char *board_name(void) { return BOARD_NAME; }   // the folder name, set by CMake
bool board_init(bool relay_on) { return !board_bsp.init || board_bsp.init(relay_on); }

bool board_has_relay(void) { return board_bsp.relay_set; }
bool board_has_temperature(void) { return board_bsp.temperature_read; }

void board_relay_set(bool on) { if (board_bsp.relay_set) board_bsp.relay_set(on); }
void board_relay_hold(void) { if (board_bsp.relay_hold) board_bsp.relay_hold(); }
bool board_switch_read(void) { return board_bsp.switch_read && board_bsp.switch_read(); }
bool board_button_read(void) { return board_bsp.button_read && board_bsp.button_read(); }
void board_led_set(bool on) { if (board_bsp.led_set) board_bsp.led_set(on); }
bool board_temperature_read(float *c) { return board_bsp.temperature_read && board_bsp.temperature_read(c); }
float board_hot_c(void) { return board_bsp.hot_c; }
float board_cool_c(void) { return board_bsp.cool_c; }
