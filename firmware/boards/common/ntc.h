// Temperature from an NTC thermistor. For boards where it sits between the ADC pin and GND,
// with a fixed resistor up to the supply.
#pragma once
#include <math.h>
#include <stdbool.h>

typedef struct {
    float supply_mv, resistor_ohm, ntc_ohm_25c, beta;
} ntc_t;

static inline bool ntc_celsius(const ntc_t *n, float mv, float *celsius)
{
    if (mv <= 0 || mv >= n->supply_mv) return false;
    float ohm = n->resistor_ohm * mv / (n->supply_mv - mv);
    *celsius = 1.0f / (1.0f / 298.15f + logf(ohm / n->ntc_ohm_25c) / n->beta) - 273.15f;
    return true;
}
