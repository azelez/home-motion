#include "light_control.h"

#include <stdatomic.h>

#include "board.h"

#define DEBOUNCE_MS 50
#define NO_REQUEST  (-1)

typedef struct {
    bool ready, stable, candidate;
    uint32_t since;
} input_t;

static atomic_bool s_on, s_blocked;
static atomic_int s_request = NO_REQUEST;
static switch_type_t s_type;
static input_t s_switch, s_button;

// True once each time the input settles in a new position. The first position is not a change,
// so a switch that is already closed at power-up does nothing.
static bool changed(input_t *in, bool raw, uint32_t now)
{
    if (!in->ready) {
        *in = (input_t){.ready = true, .stable = raw, .candidate = raw, .since = now};
        return false;
    }
    if (raw != in->candidate) {
        in->candidate = raw;
        in->since = now;
    }
    if (in->candidate == in->stable || now - in->since < DEBOUNCE_MS) return false;
    in->stable = in->candidate;
    return true;
}

static void set(bool on)
{
    atomic_store(&s_on, on);
    board_relay_set(on);
    board_led_set(on);
}

void light_init(bool on, switch_type_t type)
{
    s_type = type;
    s_switch = s_button = (input_t){0};
    atomic_store(&s_request, NO_REQUEST);
    atomic_store(&s_blocked, false);
    set(on && board_has_relay());
}

void light_step(uint32_t now, bool blocked)
{
    if (!board_has_relay()) return;
    bool on = atomic_load(&s_on);
    bool want = on;

    // Always read the inputs, so a flip made while blocked isn't acted on later.
    int request = atomic_exchange(&s_request, NO_REQUEST);
    if (request != NO_REQUEST) want = request;
    if (changed(&s_switch, board_switch_read(), now) && (s_type == SWITCH_ROCKER || s_switch.stable)) want = !want;
    if (changed(&s_button, board_button_read(), now) && s_button.stable) want = !want;

    atomic_store(&s_blocked, blocked);
    if (blocked) want = false;
    if (want != on) set(want);
}

bool light_request(bool on)
{
    if (!board_has_relay() || (on && atomic_load(&s_blocked))) return false;
    atomic_store(&s_request, on);
    return true;
}

bool light_is_on(void) { return atomic_load(&s_on); }
