# The Kconfig programs are build data: makefiles/tools/kconfiglib.build.yaml.
# The file included here is generated from it (`just generate-config-data`);
# edit the YAML, not it.
include $(RIOTMAKE)/tools/kconfiglib.build.mk

ifeq ($(RIOT_CI_BUILD),1)
  QUIETMESSAGES=\#
endif
$(BASE_MENUCONFIG):
	@$(QUIETMESSAGES) echo "[INFO] Kconfiglib not found - getting it"
	@$(MAKE) -C $(RIOTTOOLS)/kconfiglib > /dev/null
	@$(QUIETMESSAGES) echo "[INFO] Kconfiglib downloaded"


$(GENCONFIG): $(BASE_MENUCONFIG)
