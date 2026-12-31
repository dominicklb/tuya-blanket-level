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

# Auto-off timer values the controller accepts. Confirmed on the controller:
# see the README.
TIMER_OPTIONS = ["12_hr"]

ISSUE_KEY_REJECTED = "key_rejected_{}"
