# Configure the programmer related variables; the flash command is
# generated from programmer.flash.yaml (step G3-2)
include $(RIOTMAKE)/tools/programmer.flash.inc.mk

# The reset command: generated from programmer.debug.yaml (step G2A-2)
include $(RIOTMAKE)/tools/programmer.debug.inc.mk
