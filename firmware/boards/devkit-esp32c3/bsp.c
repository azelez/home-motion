// ESP32-C3 USB development board: a safe, low-voltage stand-in for the Shelly.
// The "light" is an LED and resistor from GPIO4 to GND. The "wall switch" connects GPIO5 to GND.
// The BOOT button is the device button. The chip's own temperature stands in for the sensor.
#include "bsp.h"
#include "driver/gpio.h"
#include "driver/temperature_sensor.h"

#define RELAY  GPIO_NUM_4
#define SWITCH GPIO_NUM_5
#define BUTTON GPIO_NUM_9

static temperature_sensor_handle_t s_sensor;

static void relay_set(bool on) { gpio_set_level(RELAY, on); }
static bool switch_read(void) { return gpio_get_level(SWITCH) == 0; }
static bool button_read(void) { return gpio_get_level(BUTTON) == 0; }
static void relay_hold(void) { gpio_hold_en(RELAY); }
static bool temperature_read(float *c) { return temperature_sensor_get_celsius(s_sensor, c) == ESP_OK; }

static bool init(bool relay_on)
{
    relay_set(relay_on);   // level first, so enabling the output can't glitch
    const gpio_config_t out = {.pin_bit_mask = BIT64(RELAY), .mode = GPIO_MODE_OUTPUT};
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
    .temperature_read = temperature_read,
    .hot_c = 80,
    .cool_c = 65,
};
