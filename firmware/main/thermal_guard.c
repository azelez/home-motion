#include "thermal_guard.h"

#include "board.h"

#define SAMPLE_MS   1000
#define HOT_COUNT   3    // readings in a row, so one bad sample doesn't cut the light
#define FAIL_COUNT  5

static bool s_started, s_hot, s_failed, s_valid;
static int s_hot_count, s_fail_count;
static uint32_t s_last;
static float s_celsius;

void thermal_init(void)
{
    s_started = s_hot = s_failed = s_valid = false;
    s_hot_count = s_fail_count = 0;
}

bool thermal_step(uint32_t now)
{
    if (!board_has_temperature()) return false;
    if (s_started && now - s_last < SAMPLE_MS) return s_hot || s_failed;
    s_started = true;
    s_last = now;

    float c;
    s_valid = board_temperature_read(&c);
    if (!s_valid) {
        if (s_fail_count < FAIL_COUNT) s_fail_count++;
        s_failed = s_fail_count >= FAIL_COUNT;
        return s_hot || s_failed;
    }
    s_celsius = c;
    s_fail_count = 0;
    s_failed = false;
    if (c >= board_hot_c()) {
        if (s_hot_count < HOT_COUNT) s_hot_count++;
        if (s_hot_count >= HOT_COUNT) s_hot = true;
    } else {
        s_hot_count = 0;
        if (c <= board_cool_c()) s_hot = false;   // stays blocked until properly cool
    }
    return s_hot || s_failed;
}

bool thermal_sensor_failed(void) { return s_failed; }

bool thermal_celsius(float *celsius)
{
    *celsius = s_celsius;
    return s_valid;
}
