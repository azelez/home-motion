#include "device.h"

#include <stdatomic.h>

#include "board.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "light_control.h"
#include "sdkconfig.h"
#include "thermal_guard.h"

#define STEP_MS          10
#define CRASH_LIMIT      3
#define STABLE_MS        (5 * 60 * 1000)    // running this long forgets earlier crashes
#define SAFE_MODE_MS     (30 * 60 * 1000)   // then try a normal start, once the light is off

#ifdef CONFIG_LIGHT_SWITCH_MOMENTARY
#define SWITCH_TYPE SWITCH_MOMENTARY
#else
#define SWITCH_TYPE SWITCH_ROCKER
#endif

static const char *TAG = "device";

// Survives a restart but not a power cut. The check value rejects leftovers from other firmware.
typedef struct {
    uint32_t light_on, crashes, check;
} saved_t;
RTC_NOINIT_ATTR static saved_t s_saved;
#define CHECK(s) ((s).light_on * 31 + (s).crashes * 131 + 0x4c495445)

static bool s_safe_mode, s_board_ok;
static atomic_uint s_flags;
static atomic_int s_celsius;

static void save(bool on, uint32_t crashes)
{
    s_saved.light_on = on;
    s_saved.crashes = crashes;
    s_saved.check = CHECK(s_saved);
}

static void device_task(void *arg)
{
    esp_task_wdt_add(NULL);   // if this task hangs, boards with a relay restart
    bool was_blocked = false;
    while (true) {
        uint32_t now = (uint32_t)(esp_timer_get_time() / 1000);
        bool blocked = thermal_step(now) || !s_board_ok;
        light_step(now, blocked);
        bool on = light_is_on();

        float c;
        bool has_temp = thermal_celsius(&c);
        atomic_store(&s_celsius, has_temp ? (int)c : 0);
        atomic_store(&s_flags, (board_has_relay() ? DEVICE_HAS_RELAY : 0) | (on ? DEVICE_LIGHT_ON : 0) |
                     (blocked ? DEVICE_BLOCKED : 0) | (has_temp ? DEVICE_HAS_TEMP : 0) |
                     (thermal_sensor_failed() ? DEVICE_SENSOR_FAILED : 0));
        if (blocked != was_blocked) {
            if (blocked) ESP_LOGE(TAG, "Light blocked: %s", !s_board_ok ? "hardware setup failed" :
                                  thermal_sensor_failed() ? "temperature sensor failed" : "too hot");
            else ESP_LOGI(TAG, "Light allowed again");
            was_blocked = blocked;
        }

        uint32_t crashes = s_saved.crashes;
        if (!s_safe_mode && now > STABLE_MS) crashes = 0;
        if (on != s_saved.light_on || crashes != s_saved.crashes) save(on, crashes);
        if (s_safe_mode && now > SAFE_MODE_MS && !on) {
            save(false, 0);
            device_restart();
        }
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(STEP_MS));
    }
}

bool device_start(void)
{
    esp_reset_reason_t reason = esp_reset_reason();
    bool crashed = reason == ESP_RST_PANIC || reason == ESP_RST_INT_WDT ||
                   reason == ESP_RST_TASK_WDT || reason == ESP_RST_WDT;
    // After a power cut or brownout the light stays off.
    if (s_saved.check != CHECK(s_saved) || !(crashed || reason == ESP_RST_SW)) save(false, 0);
    if (crashed) save(s_saved.light_on, s_saved.crashes + 1);

    bool on = s_saved.light_on && board_has_relay();
    s_board_ok = board_init(on);
    thermal_init();
    light_init(on && s_board_ok, SWITCH_TYPE);
    s_safe_mode = board_has_relay() && s_saved.crashes >= CRASH_LIMIT;

    ESP_LOGI(TAG, "Board: %s", board_name());
    if (!s_board_ok) ESP_LOGE(TAG, "Hardware setup failed");
    if (board_has_relay() && !board_has_temperature()) ESP_LOGW(TAG, "No overheating protection on this board");
    if (s_safe_mode) ESP_LOGE(TAG, "Crashed %u times: only the light is running", (unsigned)s_saved.crashes);
    if (xTaskCreate(device_task, "device", 4096, NULL, 10, NULL) != pdPASS) {
        board_relay_set(false);
        abort();
    }
    return !s_safe_mode;
}

uint8_t device_flags(void) { return atomic_load(&s_flags); }

int8_t device_celsius(void)
{
    int c = atomic_load(&s_celsius);
    return c < -128 ? -128 : c > 127 ? 127 : c;
}

void device_restart(void)
{
    board_relay_hold();
    esp_restart();
}
