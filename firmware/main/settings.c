#include "settings.h"

#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include "esp_log.h"
#include "esp_netif_sntp.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "light_control.h"
#include "nvs.h"

#define CLOCK_VALID 1700000000   // any earlier time means the clock was never set
#define NVS_SPACE   "home-motion"
#define NVS_KEY     "settings"

static const char *TAG = "settings";
static settings_t s_settings = {.version = SETTINGS_VERSION};
static SemaphoreHandle_t s_lock;

static void apply_time_zone(void)   // call with s_lock held
{
    setenv("TZ", s_settings.tz[0] ? s_settings.tz : "UTC0", 1);
    tzset();
}

static void schedule_task(void *arg)
{
    int last = -1;
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        time_t now = time(NULL);
        if (now < CLOCK_VALID) continue;   // no clock yet: the schedule waits
        struct tm local;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        localtime_r(&now, &local);
        int minute = local.tm_hour * 60 + local.tm_min;
        int key = local.tm_wday * 24 * 60 + minute;
        int action = key == last ? -1 : schedule_action(&s_settings, local.tm_wday, minute);
        xSemaphoreGive(s_lock);
        if (key == last) continue;
        last = key;
        if (action < 0) continue;
        bool ok = light_request(action);
        ESP_LOGI(TAG, "Schedule: light %s at %02d:%02d%s", action ? "on" : "off", local.tm_hour, local.tm_min,
                 ok ? "" : " refused (no relay, or kept off for safety)");
    }
}

void settings_start(void)
{
    s_lock = xSemaphoreCreateMutex();
    settings_t saved;
    size_t size = sizeof(saved);
    nvs_handle_t nvs;
    if (nvs_open(NVS_SPACE, NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_blob(nvs, NVS_KEY, &saved, &size) == ESP_OK && size == sizeof(saved) && settings_valid(&saved)) {
            s_settings = saved;
        }
        nvs_close(nvs);
    }
    apply_time_zone();
    ESP_LOGI(TAG, "Name \"%s\", %u scheduled times", s_settings.name, s_settings.count);
    xTaskCreate(schedule_task, "schedule", 3072, NULL, 4, NULL);
}

void clock_start(void)
{
    esp_sntp_config_t config = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    config.wait_for_sync = false;
    if (esp_netif_sntp_init(&config) != ESP_OK) ESP_LOGW(TAG, "Internet time unavailable; the app sets the clock");
}

bool settings_write(const settings_msg_t *msg)
{
    if (!settings_valid(&msg->settings)) return false;
    nvs_handle_t nvs;
    if (nvs_open(NVS_SPACE, NVS_READWRITE, &nvs) != ESP_OK) return false;
    bool ok = nvs_set_blob(nvs, NVS_KEY, &msg->settings, sizeof(msg->settings)) == ESP_OK && nvs_commit(nvs) == ESP_OK;
    nvs_close(nvs);
    if (!ok) return false;

    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_settings = msg->settings;
    apply_time_zone();
    time_t now = time(NULL);
    if (msg->unix_time >= CLOCK_VALID && (now < CLOCK_VALID || llabs((long long)now - msg->unix_time) > 30)) {
        const struct timeval tv = {.tv_sec = msg->unix_time};
        settimeofday(&tv, NULL);
    }
    xSemaphoreGive(s_lock);
    ESP_LOGI(TAG, "Saved: name \"%s\", %u scheduled times", msg->settings.name, msg->settings.count);
    return true;
}

void settings_name(char name[40])
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    memcpy(name, s_settings.name, sizeof(s_settings.name));
    xSemaphoreGive(s_lock);
}

void settings_read(settings_msg_t *msg)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    msg->settings = s_settings;
    xSemaphoreGive(s_lock);
    time_t now = time(NULL);
    msg->unix_time = now < CLOCK_VALID ? 0 : (uint32_t)now;
}
