# SPDX-License-Identifier: GPL-2.0-only
LINUXINCLUDE += -I$(srctree)/

obj-$(CONFIG_OPLUS_FEATURE_SCHED_ASSIST) += oplus_bsp_sched_assist.o

oplus_bsp_sched_assist-y := sched_assist.o sa_common.o sa_sysfs.o sa_exec.o
oplus_bsp_sched_assist-y += sa_fair.o sa_jankinfo.o sa_oemdata.o sa_priority.o
oplus_bsp_sched_assist-y += sched_assist_locking.o
oplus_bsp_sched_assist-$(CONFIG_OPLUS_FEATURE_SCHED_DDL) += sa_ddl.o
oplus_bsp_sched_assist-$(CONFIG_OPLUS_SCHED_GROUP_OPT) += sa_group.o
oplus_bsp_sched_assist-$(CONFIG_OPLUS_CPU_AUDIO_PERF) += sa_audio.o
oplus_bsp_sched_assist-$(CONFIG_OPLUS_FEATURE_LOADBALANCE) += sa_balance.o
oplus_bsp_sched_assist-$(CONFIG_OPLUS_FEATURE_PIPELINE) += sa_pipeline.o
