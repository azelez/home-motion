// Original ESP32 (WROOM-32) USB development board.
// The blue LED on GPIO2 stands in for a light, so light control and schedules can be tried
// safely. The BOOT button (GPIO0) is the device button. No wall switch, no temperature sensor.
#include "bsp.h"
#include "driver/gpio.h"

#define LIGHT  GPIO_NUM_2
#define BUTTON GPIO_NUM_0

static void relay_set(bool on) { gpio_set_level(LIGHT, on); }
static void relay_hold(void) { gpio_hold_en(LIGHT); }
static bool button_read(void) { return gpio_get_level(BUTTON) == 0; }

static bool init(bool relay_on)
{
    relay_set(relay_on);   // level first, so enabling the output can't glitch
    const gpio_config_t out = {.pin_bit_mask = BIT64(LIGHT), .mode = GPIO_MODE_OUTPUT};
    const gpio_config_t in = {.pin_bit_mask = BIT64(BUTTON), .mode = GPIO_MODE_INPUT,
                              .pull_up_en = GPIO_PULLUP_ENABLE};
    bool ok = gpio_config(&out) == ESP_OK && gpio_config(&in) == ESP_OK;
    gpio_hold_dis(LIGHT);
    return ok;
}

const bsp_t board_bsp = {
    .init = init,
    .relay_set = relay_set,
    .relay_hold = relay_hold,
    .button_read = button_read,
};
