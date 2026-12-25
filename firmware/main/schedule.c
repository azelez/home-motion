#include "schedule.h"

#include <string.h>

bool settings_valid(const settings_t *s)
{
    if (s->version != SETTINGS_VERSION || s->count > MAX_RULES) return false;
    if (!memchr(s->name, 0, sizeof(s->name)) || !memchr(s->tz, 0, sizeof(s->tz))) return false;
    for (int i = 0; i < s->count; i++) {
        const rule_t *r = &s->rules[i];
        if (r->days == 0 || r->days > 0x7f || r->minute >= 24 * 60 || r->on > 1) return false;
    }
    return true;
}

int schedule_action(const settings_t *s, int weekday, int minute)
{
    int action = -1;
    for (int i = 0; i < s->count; i++) {
        const rule_t *r = &s->rules[i];
        if ((r->days & (1 << weekday)) && r->minute == minute) action = r->on;
    }
    return action;
}
