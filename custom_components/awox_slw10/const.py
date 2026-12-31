"""Constants for the Awox SL-W10 light."""

DOMAIN = "awox_slw10"

CONF_HOST = "host"

API_PORT = 34000
MIRED_COOL = 153
MIRED_WARM = 370
MIN_KELVIN = round(1_000_000 / MIRED_WARM)
MAX_KELVIN = round(1_000_000 / MIRED_COOL)
