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

## 真机黑屏：根因与修复（2026-11-27 首次刷机）

首次把 194 镜像刷入 `vermeer`（PYB110，ColorOS 17）后黑屏。恢复原 `boot_a` 后，
`/data/vendor/diag/last_kmsg` 保留了失败启动的完整日志（版本行
`5.15.194-android13-11-g48ad4fb0f8da0-ab10020158-4k`，已留档到
`docs/evidence/last_kmsg_194_failed_boot.txt`）：

```
[0.365964] Unable to handle kernel paging request at virtual address abcdabcdacbdae14
[0.366450] pc : enqueue_ux_thread+0x58/0x1d8
[0.366464] lr : android_rvh_enqueue_task_handler+0x1c/0x2c
[0.366591] Call trace:
           enqueue_ux_thread
           android_rvh_enqueue_task_handler
           __traceiter_android_rvh_enqueue_task
           enqueue_task
           wake_up_new_task
           kernel_clone
           kthreadd
[0.366693] Kernel panic - not syncing: Oops: Fatal exception
```

反汇编定位到 `oplus_set_enqueue_time()` 中的 `ots->enqueue_time = ...`，其中
`ots` 来自 `task->android_oem_data1[0]`，值为 `0xabcdabcdacbdadbc`——既不是
NULL 也不在 `ERR_PTR` 区间，绕过了 `IS_ERR_OR_NULL()` 检查。

### 冲突来源

厂商预编译模块 `mi_schedule.ko`（来自 vendor_boot ramdisk）与 OPLUS 共用
`android_oem_data1`：

- `get_mi_task_struct()` 用 `task+3392`（槽位 0）存放魔数
  `0xabcdabcdacbdadbc`，真正的 per-task 指针放在 `task+3400`（槽位 1）。
- OPLUS 原本把 `oplus_task_struct *` 也放在槽位 0（`OTS_IDX 0`）。
- `mi_schedule` 后写入的魔数被 OPLUS 当成指针解引用 → 早期启动即 panic。

### 修复

1. `OTS_IDX` 由 `0` 改为 `3`（槽位 1 被 `mi_schedule` 占用，槽位 2/4/5 在
   vendor 模块里存在无关结构体的同名偏移命中，槽位 3 最干净）。
2. `get_oplus_task_struct()` 增加双重校验：`virt_addr_valid(ots)` 且
   `ots->task == t`；任何外来标签/陈旧指针都按“无 ots”处理，不再 panic。
3. `sa_oemdata.c` 的 dup/free/全量补齐路径统一走该校验，free 时无条件清槽位。

该冲突在原始 OPLUS（QCOM）树中不存在，因为那边 `mi_schedule` 与 sched_assist
共享同一套 `oplus_task_struct` 约定；本移植运行在 ColorOS ROM 的预编译模块之上，
必须显式避开其槽位。

### 修复后重建验证

`./rebuild.sh --reseed` 再次 `EXIT=0`，6 个配置仍全部 `=y`，15 个 OPLUS 目标
文件全部生成。反汇编确认修复真的进入产物：

```
enqueue_ux_thread:
    add  x20, x19, #3416        ; android_oem_data1[3]
    ldar x24, [x20]
    and  x8, x24, #0xffffc000000000
    cmp  x8, #0xffffc000000000  ; virt_addr_valid 快路径
    bl   pfn_is_map_memory      ; 确认落在线性映射
    ldar x8, [x24, #64]         ; ots->task
    cmp  x8, x19                ; 必须等于当前 task
```

新镜像 `android13-5.15.194-2025-12-boot.img`，
sha256 `2fa1b8b2c0439d1825a0c0f58d38366434dc9de8e5d712ab529556eb0b54344f`。
该版本尚待真机复测。

## 真机对照：vendor 模块不能删

后续在 `vermeer` 上做了三组对照（vbmeta flags=3 关闭 verity 的前提下）：

| 刷入的 vendor_dlkm | 结果 |
|---|---|
| 原始镜像（逐字节同底包，md5 `92148a20…`） | 正常开机 |
| 只重打、不删任何模块 | 正常开机 |
| 只删 `millet_binder.ko`（min1） | 卡第一屏 |
| 全删 7 个 millet/binder 模块 | 卡第一屏 |

结论：ColorOS ROM 的早期启动依赖 millet/binder 栈，删除任何一个都会卡屏。因此
放弃删模块的方案，改为给 `binder_transaction` 追加 OPLUS 私有字段
`oplus_binder_data`，`binder_sched.c` 的 12 处访问全部改用它，
`android_vendor_data1` 引用降为 0。重新 `--reseed` 构建 `EXIT=0`，6 个配置
全部 `=y`，15 个 OPLUS 目标文件齐全，无编译错误。

## 最小化部署：sched_assist 延迟启用

真机运行时二分结果：

| 配置 | 结果 |
|---|---|
| 开机即启用 `sched_assist`（init 自动调用） | 约 50 秒硬挂死，hypervisor watchdog 复位 |
| 启动后运行时写 `sched_assist_enabled=1` | 稳定存活 120 秒以上 |
| 关闭 `async_ux_enable` | 仍在约 50 秒挂死，排除 async UX |

因此当前最小可用部署改为：init 阶段不启用，`schedule_delayed_work` 延迟
90 秒后在系统完成启动、负载稳定时自动调用
`enable_sched_assist(OPLUS_UX_HOOK_MASK)`。UX 加速在开机约 90 秒后生效；
启动期不再触发挂死。后续定位到根因后应改回开机即启用。

模块仓库：https://github.com/fanziyun/Sail_oplus_module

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
