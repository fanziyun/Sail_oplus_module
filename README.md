# Sail OPLUS UX Module

ABK 自定义外部内核模块（custom external kernel module），把 ColorOS 的 OPLUS UX
调度栈（`eas_opt` / `sched_assist` / `binder_strategy`）以**源码覆盖 + 核心钩子
注入**的方式带进 android13-5.15.194 的 ABK 构建树。

模块本身不产出独立 `.ko`；它在 ABK 的 `after_patch` / `before_build` 阶段把代码
写进内核树并打开配置，最终随 `Image` 以 built-in 形式编译，与移植提交
`8840355ac`（Sailboat-Kernel-ColorOS，分支 `sailboat-main`）的行为一致。

## 仓库结构

```
Sail_oplus_module/
├── module.conf                       ABK 模块元数据
├── setup.sh                          ABK 外部模块入口（按阶段分发）
├── files/drivers/oplus/              OPLUS 驱动源码（48 个文件，逐字节同移植提交）
├── scripts/
│   ├── libabk.sh                     日志 / 环境 / defconfig 辅助函数
│   ├── sail_oplus_setup.sh           安装源码、打补丁、开配置
│   ├── wire_drivers_tree.py          drivers/Kconfig + drivers/Makefile 接线（幂等）
│   ├── patch_binder_core.py          binder.c 三处 hook 调用点（幂等）
│   └── patch_binder_hooks.py         trace/hooks/binder.h 声明（幂等）
├── docs/
│   ├── PORTING.md                    移植说明（模块视角）
│   └── reference/                    原始移植指南与核心补丁，供审计
└── LICENSE
```

## 使用方法

在 ABK 工作区的 `.local-build/env.sh` 中启用自定义外部模块：

```sh
export USE_CUSTOM_EXTERNAL_MODULES="true"
export CUSTOM_EXTERNAL_MODULES="/abs/path/Sail_oplus_module;after_patch|/abs/path/Sail_oplus_module;before_build"
```

本地路径必须是绝对路径，或相对 `ROOT_DIR` 且以 `./` / `../` 开头；已发布到
Git 仓库后可直接换成 URL（当前仓库）：

```sh
export CUSTOM_EXTERNAL_MODULES="https://github.com/fanziyun/Sail_oplus_module.git;after_patch|https://github.com/fanziyun/Sail_oplus_module.git;before_build"
```

也可以使用 `ci-build-parity` skill 的 `scripts/add-custom-module.sh` 修改清单；
改了任何 knob 之后都要带 `--reseed` 重新构建：

```sh
./rebuild.sh --reseed --allow-dirty-template
```

本地（非 CI）构建还有一个硬性条件：`USE_CUSTOM_EXTERNAL_MODULES` 必须为
`true`，否则 ABK 会静默清空模块清单并跳过注入。

## 阶段行为

| 阶段 | 动作 |
|---|---|
| `after_patch` | 安装 `drivers/oplus` 源码；接线 `drivers/Kconfig`、`drivers/Makefile`；注入 binder 三个 vendor hook 调用点与声明 |
| `before_build` | 重复上述动作；把 6 个 `CONFIG_OPLUS_*` 写进 `$DEFCONFIG` 并逐项校验 |

两个阶段都做安装/补丁，是因为 ABK 可能在阶段之间重置内核树；所有操作都是幂等
的，重复执行不会产生重复行或重复声明。

写入配置时会同时更新 `$DEFCONFIG` 和 `$DEFCONFIG.orig`。原因是 ABK 在
`before_build` 之后会执行 `prepare_defconfig_fragment()`：它把两者差异写进
`ksu.fragment`，随后用 `.orig` 还原 `$DEFCONFIG`；而 5.15 的 legacy
`build/build.sh` 不消费 `ksu.fragment`（那是 Bazel 路径的参数）。只改
`$DEFCONFIG` 会被静默还原，OPLUS 目录会编成空归档、`out/.config` 里也不会出现
这几个符号。两处都写才能保证 legacy 构建真正启用。

## 注入内容

1. `files/drivers/oplus/` → `$KERNEL_ROOT/common/drivers/oplus/`
2. `drivers/Kconfig`：最后一个 `endmenu` 之前插入
   `source "drivers/oplus/Kconfig"`
3. `drivers/Makefile`：追加 `obj-y += oplus/`
4. `drivers/android/binder.c`：
   - `binder_get_ref_for_node_olocked()`：`bool create_desc = true;`，desc 赋值后
     调用 `trace_android_vh_binder_find_desc()`，按结果 `goto skip_create_desc;`
   - `binder_cleanup_ref_olocked()`：两个 `rb_erase` 后调用
     `trace_android_vh_binder_set_desc_bit()`
   - `binder_open()`：`filp->private_data = proc;` 后调用
     `trace_android_vh_binder_desc_init()`
5. `drivers/android/binder_internal.h`：在 `struct binder_transaction` 末尾追加
   `u64 oplus_binder_data;`，OPLUS 的 per-transaction 状态改用它，不再与 ROM
   预编译模块共用 `android_vendor_data1`（`millet_binder` 依赖该字段，删模块
   会导致卡第一屏，不能走删模块的路）。
6. `include/trace/hooks/binder.h`：`struct rb_node;` 前置声明，
   `#endif` 前追加三个 `DECLARE_HOOK`
6. `$DEFCONFIG` 打开：

   ```
   CONFIG_OPLUS_FEATURE_EAS_OPT=y
   CONFIG_OPLUS_FEATURE_FAKE_CAP=y
   CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y
   CONFIG_OPLUS_CPU_AUDIO_PERF=y
   CONFIG_OPLUS_BINDER_STRATEGY=y
   CONFIG_OPLUS_BINDER_REF_OPT=y
   ```

   其余 OPLUS 功能（DDL / LOADBALANCE / PIPELINE / GROUP_OPT / FRAME_BOOST /
   SCHED_SPREAD / LOCKING_STRATEGY）保持 `n`。

任何锚点找不到、或补丁结果缺少标记时，`setup.sh` 直接失败，不会带着未注入的
binder 继续构建。

## 验证

构建日志里应出现且成对：

```
preparing custom module #N (after_patch/module): <url>
preparing custom module #M (before_build/module): <url>
running custom module [after_patch]: <url>
running custom module [before_build]: <url>
[ABK OPLUS UX] done
```

构建后检查：

- `$KERNEL_ROOT/common/arch/arm64/configs/gki_defconfig` 里 6 个符号均为 `=y`
- `out/.../.config` 中 `CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y` 等仍然生效
- `common/drivers/oplus/sched/sched_assist/built-in.a` 等归档存在
- 真机 dmesg 出现 `sched assist init succeed`、`eas_opt` / `oplus_binder_strategy`
  init 成功；`/proc/oplus_scheduler/sched_assist/*`、`/proc/oplus_binder/ux_flag`、
  `/proc/eas_opt/*` 节点齐全

本机完整构建的实测数据与证据见 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。

## 已知限制

- 仅面向 **android13-5.15.194**（用户确认的目标基线）。
- ColorOS ROM 预编译的 `mi_schedule.ko` 用 `task->android_oem_data1[0]` 存放魔数
  `0xabcdabcdacbdadbc`、槽位 1 存自己的指针。模块因此把 OPLUS 的 `OTS_IDX`
  设为 3，并在 `get_oplus_task_struct()` 里校验指针与归属，避免槽位冲突导致
  启动 panic。详见 `docs/VERIFICATION.md`。
- ROM 的 millet/binder 栈（`millet_binder`、`binder_gki`、`millet_core` 等）
  在早期启动中必需，实测删除任一（哪怕只删 `millet_binder.ko`）都会卡第一屏。
  模块不再尝试删除它们，而是给 `binder_transaction` 追加私有字段
  `oplus_binder_data`，与 `android_vendor_data1` 彻底解耦。
- 194 底座编出的 boot 在 K70 真机上黑屏的问题此前未解决（指南定位为底座/配置
  问题）；本模块保证的是“注入结果与移植提交一致”，并已针对上述 oem_data
  冲突加固，但真机可开机性仍以实测为准。
- `sched_assist_locking.c` 在本树没有 `CONFIG_LOCKING_PROTECT`，编译为空对象，
  最小 UX 链路不依赖它。
- `trans_ctrl.c` 未移植，`CONFIG_OPLUS_BINDER_TRANS_CTRL` 已从 Kconfig 移除。

## 许可证

GPL-2.0-only。驱动源码版权归 OPLUS 所有，文件头保留原始 SPDX 标识。
