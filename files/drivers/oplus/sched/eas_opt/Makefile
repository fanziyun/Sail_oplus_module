# SPDX-License-Identifier: GPL-2.0-only
LINUXINCLUDE += -I$(srctree)/

obj-$(CONFIG_OPLUS_FEATURE_EAS_OPT) += oplus_bsp_eas_opt.o

oplus_bsp_eas_opt-y := eas_opt.o
oplus_bsp_eas_opt-$(CONFIG_OPLUS_FEATURE_FAKE_CAP) += fake_cap.o
