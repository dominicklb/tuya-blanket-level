"""Constants for Tuya Blanket Local."""

DOMAIN = "tuya_blanket_level"
TUYA_DOMAIN = "tuya"
NAME = "Tuya Blanket Local"

# Electric blankets are Tuya category "dr".
BLANKET_CATEGORY = "dr"

# Data point codes, as the Tuya integration names them. Each blanket's own
# code -> data point number map is read from Tuya when it is added.
CODE_POWER = "switch"
CODE_LEVEL = "temp_set"
CODE_TIMER = "countdown_set"
CODE_PREHEAT = "preheat"
KNOWN_CODES = (CODE_POWER, CODE_LEVEL, CODE_TIMER, CODE_PREHEAT)

# Config entry data
CONF_DEVICES = "devices"
CONF_NAME = "name"
CONF_LOCAL_KEY = "local_key"
CONF_HOST = "host"
CONF_PRODUCT_ID = "product_id"
CONF_PRODUCT_NAME = "product_name"
CONF_DPS = "dps"
CONF_LEVEL_RANGE = "level_range"

# Data points Tuya's own spec leaves out, by product. Learned by changing each
# setting in the maker's app and watching what the controller reported (see the
# README). Our own codes, since Tuya has no names for them.
CODE_SCHEDULES = "schedules"
CODE_FAULT = "fault"
SCHEDULES = (1, 2)
SCHEDULE_FIELDS = ("level", "start_hour", "start_minute", "end_hour", "end_minute")


def schedule_code(number: int, field: str) -> str:
    """Our code for one field of one built-in schedule, e.g. schedule_1_level."""
    return f"schedule_{number}_{field}"


PRODUCT_EXTRA_DPS: dict[str, dict[str, int]] = {
    # Beautyrest Secure Comfort (E&E Co.): two daily schedules, each a heat
    # level (0 = off) with a start and an end time, a switch that activates
    # them (the clock icon on the controller), and a fault flag.
    "zqa5ujrmha74xtrv": {
        **{
            schedule_code(number, field): 106 + 5 * (number - 1) + index
            for number in SCHEDULES
            for index, field in enumerate(SCHEDULE_FIELDS)
        },
        CODE_SCHEDULES: 116,
        CODE_FAULT: 117,
    },
}

# Auto-off timer values: 1 to 12 hours in half hours, as the maker's app offers
# them (the controller reports "1_hr_30_min" and so on). Tuya's spec also lists
# "cancel", which we never send: it may turn the auto-off safety timer off.
TIMER_OPTIONS = [
    *(f"{hours}_hr{half}" for hours in range(1, 12) for half in ("", "_30_min")),
    "12_hr",
]

ISSUE_KEY_REJECTED = "key_rejected_{}"
