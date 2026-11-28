# Generated from board_aliases.inc.yaml by dist/tools/config_data/config_data.py.
# Do not edit: change board_aliases.inc.yaml and run `just generate-config-data`.

# define board aliases as follows
# BOARD_ALIAS += alias-name:real-name
BOARD_ALIAS += feather-nrf52840:adafruit-feather-nrf52840-express
BOARD_ALIAS += feather-nrf52840-sense:adafruit-feather-nrf52840-sense

# default to native32 or native64 depending on host platform
BOARD_ALIAS += native:native$(_platform_bits)
