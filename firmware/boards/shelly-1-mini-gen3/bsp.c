// Shelly 1 Mini Gen3 (ESP-Shelly-C38F, an ESP32-C3 derivative with 8 MB flash).
//
// NOT YET TRIED ON A REAL DEVICE. Pins and sensor values come from
// https://devices.esphome.io/devices/Shelly-1-Mini-Gen3 and must be confirmed on the bench,
// disconnected from mains. The temperature limits are cautious guesses, not Shelly's own.
#include "bsp.h"
#include "driver/gpio.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "ntc.h"

#define LED      GPIO_NUM_0    // lit when low
#define BUTTON   GPIO_NUM_1    // low when pressed
#define NTC_ADC  ADC_CHANNEL_3 // GPIO3
#define RELAY    GPIO_NUM_7
#define SWITCH   GPIO_NUM_10   // high when the wall switch is closed

static const ntc_t NTC = {.supply_mv = 3300, .resistor_ohm = 10000, .ntc_ohm_25c = 10000, .beta = 3350};
static adc_oneshot_unit_handle_t s_adc;
static adc_cali_handle_t s_cali;

static void relay_set(bool on) { gpio_set_level(RELAY, on); }
static void relay_hold(void) { gpio_hold_en(RELAY); }
static bool switch_read(void) { return gpio_get_level(SWITCH) == 1; }
static bool button_read(void) { return gpio_get_level(BUTTON) == 0; }
static void led_set(bool on) { gpio_set_level(LED, !on); }

static bool temperature_read(float *celsius)
{
    int raw, mv;
    if (!s_adc || !s_cali || adc_oneshot_read(s_adc, NTC_ADC, &raw) != ESP_OK) return false;
    // At either end of the range the sensor is shorted, disconnected, or below about -10 C.
    if (raw < 40 || raw > 4080 || adc_cali_raw_to_voltage(s_cali, raw, &mv) != ESP_OK) return false;
    return ntc_celsius(&NTC, mv, celsius);
}

static bool init_adc(void)
{
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
    const adc_oneshot_chan_cfg_t channel = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
    const adc_cali_curve_fitting_config_t cali = {
        .unit_id = ADC_UNIT_1, .chan = NTC_ADC, .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
    return adc_oneshot_new_unit(&unit, &s_adc) == ESP_OK &&
           adc_oneshot_config_channel(s_adc, NTC_ADC, &channel) == ESP_OK &&
           adc_cali_create_scheme_curve_fitting(&cali, &s_cali) == ESP_OK;
}

static bool init(bool relay_on)
{
    relay_set(relay_on);   // level first, so enabling the output can't glitch
    led_set(relay_on);
    const gpio_config_t out = {.pin_bit_mask = BIT64(RELAY) | BIT64(LED), .mode = GPIO_MODE_OUTPUT};
    const gpio_config_t sw = {.pin_bit_mask = BIT64(SWITCH), .mode = GPIO_MODE_INPUT};
    const gpio_config_t button = {.pin_bit_mask = BIT64(BUTTON), .mode = GPIO_MODE_INPUT,
                                  .pull_up_en = GPIO_PULLUP_ENABLE};
    bool ok = gpio_config(&out) == ESP_OK && gpio_config(&sw) == ESP_OK && gpio_config(&button) == ESP_OK;
    gpio_hold_dis(RELAY);
    return init_adc() && ok;
}

const bsp_t board_bsp = {
    .init = init,
    .relay_set = relay_set,
    .relay_hold = relay_hold,
    .switch_read = switch_read,
    .button_read = button_read,
    .led_set = led_set,
    .temperature_read = temperature_read,
    .hot_c = 80,
    .cool_c = 65,
};
