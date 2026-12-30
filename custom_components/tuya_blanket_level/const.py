"""Constants for Tuya Blanket Level."""

DOMAIN = "tuya_blanket_level"
TUYA_DOMAIN = "tuya"

# Electric blankets (Tuya category "dr") that report their heat level as a
# plain number under this code, for example 1 to 20.
BLANKET_CATEGORY = "dr"
LEVEL_CODE = "temp_set"

SIGNAL_UPDATE = f"{DOMAIN}_update_{{}}"
SIGNAL_REFRESH = f"{DOMAIN}_refresh"
