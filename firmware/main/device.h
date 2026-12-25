// Runs the light and the overheating protection in their own task, started before Wi-Fi.
// The wall switch therefore works without Wi-Fi, the app or sensing.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define DEVICE_HAS_RELAY     0x01
#define DEVICE_LIGHT_ON      0x02
#define DEVICE_BLOCKED       0x04   // too hot, sensor failed or hardware setup failed
#define DEVICE_HAS_TEMP      0x08   // the temperature is valid
#define DEVICE_SENSOR_FAILED 0x10

// Returns false in safe mode: after repeated crashes only the light runs, not Wi-Fi or sensing.
bool device_start(void);
uint8_t device_flags(void);
int8_t device_celsius(void);
void device_restart(void);   // use instead of esp_restart(): keeps the light as it is
