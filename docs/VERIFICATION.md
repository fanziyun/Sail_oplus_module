# 构建验证记录

本记录对应 2026-11-27 在本机 WSL `~/kci515` 工作区执行的一次完整 ABK 构建
（`./rebuild.sh --reseed`），模块以 `after_patch` + `before_build` 两个阶段注入。

## 结果摘要

| 检查项 | 结果 |
|---|---|
| 构建退出码 | `EXIT=0` |
| 模块阶段 | `preparing #1/#2`、`running [after_patch]`、`running [before_build]` 成对出现 |
| 6 个目标配置 | `out/.config` 与 `include/config/auto.conf` 中全部 `=y` |
| 其余 OPLUS 功能 | DDL / LOADBALANCE / PIPELINE / GROUP_OPT / SPREAD / JANKINFO / BAN_APP_AFFINITY / QCOM 全部 `is not set` |
| OPLUS 目标文件 | 15 个 `.o` 全部生成，归档 `built-in.a` 非空（1412/1100/812 字节等） |
| vmlinux | 含 `oplus_sched_assist_init`、`oplus_eas_opt_init`、`oplus_binder_strategy_init` 的 initcall，以及 `binder_ux_task` / `set_ux_task_to_prefer_cpu` tracepoint |
| 产物 | `android13-5.15.194-2025-12-AnyKernel3.zip` 22,706,410 字节，内含 42,265,088 字节 `Image` |
| 编译错误 | 无（`error:` / `undefined reference` / `FAILED` 均为 0） |

对照基线（同一工作区 17:28 未注入模块的构建）：AnyKernel3 由 22,624,743 字节增至
22,706,410 字节（+81,667），与新增 built-in 代码量一致。

## 复现命令

```sh
# .local-build/env.sh 中：
export USE_CUSTOM_EXTERNAL_MODULES="true"
export CUSTOM_EXTERNAL_MODULES="/abs/path/Sail_oplus_module;after_patch|/abs/path/Sail_oplus_module;before_build"

cd ~/kci515
./rebuild.sh --reseed
```

## 关键证据

构建日志（`~/kci515/build_sail_oplus2.log`）：

```
[rebuild] preparing custom module #1 (after_patch/module): .../Sail_oplus_module
[rebuild] preparing custom module #2 (before_build/module): .../Sail_oplus_module
[rebuild] running custom module [after_patch]: .../Sail_oplus_module
[ABK OPLUS UX] stage: after_patch
[ABK OPLUS UX] done
[rebuild] running custom module [before_build]: .../Sail_oplus_module
[ABK OPLUS UX] stage: before_build
[ABK OPLUS UX] done
[rebuild] build completed
```

`out/android13-5.15/common/.config`：

```
CONFIG_OPLUS_FEATURE_EAS_OPT=y
CONFIG_OPLUS_FEATURE_FAKE_CAP=y
CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y
CONFIG_OPLUS_CPU_AUDIO_PERF=y
CONFIG_OPLUS_BINDER_STRATEGY=y
CONFIG_OPLUS_BINDER_REF_OPT=y
```

`out/android13-5.15/common/drivers/oplus/` 目标文件：

```
ipc/binder_main.o  ipc/binder_sched.o  ipc/binder_sysfs.o
sched/eas_opt/eas_opt.o  sched/eas_opt/fake_cap.o
sched/sched_assist/{sched_assist,sa_common,sa_sysfs,sa_exec,sa_fair,
                    sa_jankinfo,sa_oemdata,sa_priority,sched_assist_locking}.o
```

内核树补丁落点（`common/drivers/android/binder.c`）：

```
1255: trace_android_vh_binder_find_desc(proc, &new_ref->data.desc,
1282: skip_create_desc:
1306: trace_android_vh_binder_set_desc_bit(ref->proc, ref->data.desc);
6138: trace_android_vh_binder_desc_init(proc);
```

`common/include/trace/hooks/binder.h`：`struct rb_node;`（26 行）与三个
`DECLARE_HOOK`（156/160/163 行）。

## 首次尝试暴露的静默问题（已修复）

第一次构建同样 `EXIT=0`，但 `out/.config` 里是
`# CONFIG_OPLUS_FEATURE_* is not set`，`drivers/oplus/*/built-in.a` 只有 8 字节。
原因：ABK 在 `before_build` 之后执行 `prepare_defconfig_fragment()`，把
`$DEFCONFIG` 与 `$DEFCONFIG.orig` 的差异写入 `ksu.fragment`，再用 `.orig`
还原 `$DEFCONFIG`；而 5.15 legacy `build/build.sh` 不消费 `ksu.fragment`
（仅 Bazel 通过 `--defconfig_fragment` 使用）。

修复：模块在 `before_build` 同时写入 `$DEFCONFIG` 和 `$DEFCONFIG.orig`，两处
都做 `=y` 校验。修复后重新 `--reseed` 构建即得到上述结果。

## 失败路径验证（造分歧）

把模板树的 `binder.c` 中 `new_ref->data.desc = ...` 锚点删除后执行
`CUSTOM_EXTERNAL_MODULE_STAGE=after_patch bash setup.sh`：

```
exit=1
find_desc hook call: expected exactly one anchor in .../binder.c, found 0
```

确认模块不会在锚点缺失时静默放过，而是让构建失败。

## 未验证项

- **真机启动**：本次只验证编译与注入结果。194 底座在 K70 上的黑屏问题此前
  未解决，与本模块的编译正确性无关；仍需按 `docs/PORTING.md` §8 做对照二分。
- 调度行为与帧率收益：需真机 `ux_task` 节点、logcat 与 perfetto 数据。
