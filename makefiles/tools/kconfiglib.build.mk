# Generated from kconfiglib.build.yaml by dist/tools/config_data/config_data.py.
# Do not edit: change kconfiglib.build.yaml and run `just generate-config-data`.
# The build part of makefiles/tools/kconfiglib.inc.mk, which includes this file.

# Define tools to use
MENUCONFIG ?= $(RIOTTOOLS)/kconfiglib/riot_menuconfig.py
BASE_MENUCONFIG ?= $(RIOTTOOLS)/kconfiglib/menuconfig.py
GENCONFIG := $(RIOTTOOLS)/kconfiglib/genconfig.py
