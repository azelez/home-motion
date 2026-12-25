// Overheating protection. Also blocks the relay if the sensor fails, because then
// nobody would notice the device overheating.
#pragma once
#include <stdbool.h>
#include <stdint.h>

void thermal_init(void);
bool thermal_step(uint32_t now_ms);     // true = the relay must be off
bool thermal_sensor_failed(void);
bool thermal_celsius(float *celsius);   // latest good reading; false if there is none
