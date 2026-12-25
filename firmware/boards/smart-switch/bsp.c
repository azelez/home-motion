// Our own smart switch PCB (hardware/, rev A and rev B use the same pins).
// ESP32-C3-MINI-1 or -1U. Relay through an NPN transistor (Q1) on GPIO4: high = on.
// SW3, pressed by the rocker, on GPIO5 (10k pull-up on the board): low = pressed.
// Green LED (D3) on GPIO3: high = on. BOOT button SW1 on GPIO9 is the device button.
// There is no temperature sensor on the board, so the chip's own temperature is used.
#include "bsp.h"
#include "driver/gpio.h"
#include "driver/temperature_sensor.h"

#define RELAY  GPIO_NUM_4
#define SWITCH GPIO_NUM_5
#define LED    GPIO_NUM_3
#define BUTTON GPIO_NUM_9

static temperature_sensor_handle_t s_sensor;

static void relay_set(bool on) { gpio_set_level(RELAY, on); }
static bool switch_read(void) { return gpio_get_level(SWITCH) == 0; }
static bool button_read(void) { return gpio_get_level(BUTTON) == 0; }
static void led_set(bool on) { gpio_set_level(LED, on); }
static void relay_hold(void) { gpio_hold_en(RELAY); }
static bool temperature_read(float *c) { return temperature_sensor_get_celsius(s_sensor, c) == ESP_OK; }

static bool init(bool relay_on)
{
    relay_set(relay_on);   // level first, so enabling the output can't glitch
    gpio_set_level(LED, 0);
    const gpio_config_t out = {.pin_bit_mask = BIT64(RELAY) | BIT64(LED), .mode = GPIO_MODE_OUTPUT};
    const gpio_config_t in = {.pin_bit_mask = BIT64(SWITCH) | BIT64(BUTTON), .mode = GPIO_MODE_INPUT,
                              .pull_up_en = GPIO_PULLUP_ENABLE};
    const temperature_sensor_config_t temp = TEMPERATURE_SENSOR_CONFIG_DEFAULT(20, 100);
    bool ok = gpio_config(&out) == ESP_OK && gpio_config(&in) == ESP_OK;
    gpio_hold_dis(RELAY);
    return ok && temperature_sensor_install(&temp, &s_sensor) == ESP_OK &&
           temperature_sensor_enable(s_sensor) == ESP_OK;
}

const bsp_t board_bsp = {
    .init = init,
    .relay_set = relay_set,
    .relay_hold = relay_hold,
    .switch_read = switch_read,
    .button_read = button_read,
    .led_set = led_set,
    .temperature_read = temperature_read,
    // Chip temperature, not the relay's: these are estimates, to confirm on a built board.
    .hot_c = 80,
    .cool_c = 65,
};
