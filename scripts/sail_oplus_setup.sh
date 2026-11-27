#!/usr/bin/env bash

sail_oplus_install_kernel_files() {
  local common_dir
  common_dir="$(abk_common_dir)"

  abk_require_dir "$common_dir/drivers"
  abk_require_file "$common_dir/drivers/Kconfig"
  abk_require_file "$common_dir/drivers/Makefile"
  abk_require_dir "$MODULE_DIR/files/drivers/oplus"

  mkdir -p "$common_dir/drivers/oplus"
  cp -a "$MODULE_DIR/files/drivers/oplus/." "$common_dir/drivers/oplus/"

  abk_require_file "$common_dir/drivers/oplus/Kconfig"
  abk_require_file "$common_dir/drivers/oplus/sched/Kconfig"
  abk_require_file "$common_dir/drivers/oplus/ipc/Kconfig"
  abk_require_file "$common_dir/drivers/oplus/sched/sched_assist/sched_assist.c"
  abk_require_file "$common_dir/drivers/oplus/ipc/binder_main.c"

  python3 "$MODULE_DIR/scripts/wire_drivers_tree.py" \
    "$common_dir/drivers/Kconfig" "$common_dir/drivers/Makefile"

  grep -qF 'source "drivers/oplus/Kconfig"' "$common_dir/drivers/Kconfig" \
    || abk_die "drivers/Kconfig is missing the drivers/oplus source line"
  grep -qF 'obj-y += oplus/' "$common_dir/drivers/Makefile" \
    || abk_die "drivers/Makefile is missing the drivers/oplus object line"
}

sail_oplus_patch_binder() {
  local common_dir binder_c hooks_h binder_internal_h
  common_dir="$(abk_common_dir)"
  binder_c="$common_dir/drivers/android/binder.c"
  hooks_h="$common_dir/include/trace/hooks/binder.h"
  binder_internal_h="$common_dir/drivers/android/binder_internal.h"

  abk_require_file "$binder_c"
  abk_require_file "$hooks_h"
  abk_require_file "$binder_internal_h"

  python3 "$MODULE_DIR/scripts/patch_binder_core.py" "$binder_c"
  python3 "$MODULE_DIR/scripts/patch_binder_hooks.py" "$hooks_h"
  python3 "$MODULE_DIR/scripts/patch_binder_private_field.py" "$binder_internal_h"

  grep -q "oplus_binder_data" "$binder_internal_h" \
    || abk_die "binder_internal.h is missing the OPLUS private transaction field"

  # Fail the build instead of shipping a kernel without the OPLUS UX binder hooks.
  grep -q "trace_android_vh_binder_find_desc(proc, &new_ref->data.desc" "$binder_c" \
    || abk_die "binder.c is missing the find_desc hook call"
  grep -q "goto skip_create_desc;" "$binder_c" \
    || abk_die "binder.c is missing the desc-reuse branch"
  grep -q "^skip_create_desc:" "$binder_c" \
    || abk_die "binder.c is missing the skip_create_desc label"
  grep -q "trace_android_vh_binder_set_desc_bit(ref->proc, ref->data.desc);" "$binder_c" \
    || abk_die "binder.c is missing the set_desc_bit hook call"
  grep -q "trace_android_vh_binder_desc_init(proc);" "$binder_c" \
    || abk_die "binder.c is missing the desc_init hook call"

  grep -q "^struct rb_node;" "$hooks_h" \
    || abk_die "trace/hooks/binder.h is missing the struct rb_node forward declaration"
  grep -q "DECLARE_HOOK(android_vh_binder_find_desc" "$hooks_h" \
    || abk_die "trace/hooks/binder.h is missing the find_desc hook"
  grep -q "DECLARE_HOOK(android_vh_binder_set_desc_bit" "$hooks_h" \
    || abk_die "trace/hooks/binder.h is missing the set_desc_bit hook"
  grep -q "DECLARE_HOOK(android_vh_binder_desc_init" "$hooks_h" \
    || abk_die "trace/hooks/binder.h is missing the desc_init hook"
}

sail_oplus_enable_config() {
  local cfg orig
  local -a symbols=(
    CONFIG_OPLUS_FEATURE_EAS_OPT
    CONFIG_OPLUS_FEATURE_FAKE_CAP
    CONFIG_OPLUS_FEATURE_SCHED_ASSIST
    CONFIG_OPLUS_CPU_AUDIO_PERF
    CONFIG_OPLUS_BINDER_STRATEGY
    CONFIG_OPLUS_BINDER_REF_OPT
  )

  abk_require_file "$DEFCONFIG"
  orig="${DEFCONFIG}.orig"

  # ABK's prepare_defconfig_fragment() runs after this stage: it diffs
  # $DEFCONFIG.orig against $DEFCONFIG into ksu.fragment and then restores
  # $DEFCONFIG from $DEFCONFIG.orig. The legacy 5.15 build does not consume
  # ksu.fragment (that is Bazel-only), so a change written only to $DEFCONFIG
  # is silently discarded. Write both copies so the symbols survive.
  for cfg in "${symbols[@]}"; do
    abk_enable_config "$cfg"
    if [ -f "$orig" ]; then
      abk_enable_config "$cfg" "$orig"
    fi
  done

  for cfg in "${symbols[@]}"; do
    grep -qxF "${cfg}=y" "$DEFCONFIG" \
      || abk_die "${cfg} missing from $DEFCONFIG after enabling"
    if [ -f "$orig" ]; then
      grep -qxF "${cfg}=y" "$orig" \
        || abk_die "${cfg} missing from $orig after enabling"
    else
      abk_warn "$orig is absent; legacy builds may discard the config change"
    fi
  done
}
