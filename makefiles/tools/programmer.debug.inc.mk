# Generated from programmer.debug.yaml by dist/tools/term/term.py.
# Do not edit: change programmer.debug.yaml and run `just generate-term-data`.

ifeq ($(USE_PROGRAMMER_WRAPPER_SCRIPT),1)
  PROGRAMMER_RESET ?= @$(RIOTTOOLS)/programmer/programmer.py --action Resetting --cmd "$(RESET) $(RESET_FLAGS)" --programmer "$(PROGRAMMER)" $(PROGRAMMER_VERBOSE_OPT)
else
  PROGRAMMER_RESET ?= $(RESET) $(RESET_FLAGS)
endif
