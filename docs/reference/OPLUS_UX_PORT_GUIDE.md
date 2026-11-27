# OPLUS UX 调度栈移植指南（ColorOS 移植）

本文档对应提交 `8840355ac731d903c09fd2bcbfd96efb829ff35b`（分支 `sailboat-main`，
仓库 Sailboat-Kernel-ColorOS）。用于把已完成的 OPLUS UX 调度移植迁移到其他
android13-5.15 内核树，或在本项目销毁后复原工作。

---

## 0. 一句话结论

该提交把 ColorOS 的 UX（Ultra-eXperience）调度三件套 —— `eas_opt`、`sched_assist`、
`binder_strategy` —— 以 **built-in** 方式移植进 ACK android13-5.15.194，并补齐了
OPLUS 私有的 3 个 binder vendor hook 及其核心调用点。代码编译通过、链接成功；
但以本仓库（194 底座）编出的 boot 在 K70 真机上黑屏，原因已定位为**底座/配置问题**
（裸 gki_defconfig 缺 `CONFIG_DEVTMPFS` 等启动必需项），对齐工作内核配置后仍黑屏，
未能在 194 底座上完成真机验证。

**迁移建议：直接把这些改动落到实际能开机的 5.15.225（ABK/Sailboat 构建）基线上**，
业务代码可原样复用；本文档第 3、6 节的适配点必须保留。

---

## 1. 提交 `8840355ac` 做了什么

55 个文件，+19806/−1：

| 部分 | 内容 |
|---|---|
| `drivers/oplus/`（新增） | OPLUS 三个模块的完整源码与 Kconfig/Makefile，built-in 接入 |
| `include/trace/hooks/binder.h` | 新增 3 个 `DECLARE_HOOK`：`android_vh_binder_find_desc`、`android_vh_binder_set_desc_bit`、`android_vh_binder_desc_init` |
| `drivers/android/binder.c` | 上述 3 个 hook 的调用点（共 9 行） |
| `drivers/Kconfig` / `drivers/Makefile` | `source "drivers/oplus/Kconfig"`、`obj-y += oplus/` |
| `arch/arm64/configs/oplus_ux.fragment`（新增） | 最小 UX 栈的 6 个配置项 |
| `changelog.md`（新增） | 变动记录（仓库规则要求） |
| `CLAUDE.md` | 仓库规则更新（随提交同步） |

目录结构与职责：

```
drivers/oplus/
├── Kconfig                      menu "OPLUS scheduling and binder support"
├── Makefile                     obj-y += sched/ ipc/
├── sched/
│   ├── Kconfig                  各功能开关（默认只开 SCHED_ASSIST/FAKE_CAP）
│   ├── Makefile
│   ├── eas_opt/
│   │   ├── Makefile
│   │   ├── eas_opt.c            能效优化入口（group adjust / fake cap 调度）
│   │   ├── fake_cap.c           fake capacity（/proc/eas_opt/*，1+3 集群）
│   │   └── fake_cap.h
│   └── sched_assist/            核心 UX 调度，31 个文件全量拷贝，实际编译 9 个：
│       ├── sched_assist.c       init、vendor hook 注册、task exit 通知
│       ├── sa_common.c/.h       UX 状态、ux rb-tree 维护、oem_data 存取
│       ├── sa_common_struct.h   oplus_task_struct / oplus_rq 定义
│       ├── sa_sysfs.c           /proc/oplus_scheduler/sched_assist/* 全部节点
│       ├── sa_exec.c            exec 时 UX 继承
│       ├── sa_fair.c            CFS 钩子（place_entity、check_preempt_tick 等）
│       ├── sa_jankinfo.c        掉帧信息
│       ├── sa_oemdata.c         oem_data 1 索引分配
│       ├── sa_priority.c        UX 任务抢占优先级/时间片
│       └── sched_assist_locking.c  （未启用，见 §6.8）
└── ipc/
    ├── Kconfig                  OPLUS_BINDER_STRATEGY / REF_OPT
    ├── Makefile
    ├── binder_main.c            init 与模块参数
    ├── binder_main.h
    ├── binder_sched.c           binder 侧 UX 传递、优先级继承、desc 复用
    ├── binder_sched.h
    ├── binder_sched_trace.h     tracepoint 定义（本文件 CREATE_TRACE_POINTS）
    ├── binder_sysfs.c           /proc/oplus_binder/ux_flag（含 ioctl 实现）
    └── binder_sysfs.h
```

源码来源：`oneplusoss/android_kernel_modules_and_devicetree_oneplus_sm8550`，
分支 `oneplus/sm8550_b_16.0.0_oneplus_12r`（SM8550，且带 `ux_flag` 的 ioctl 实现）。

---

## 2. 目标树与前置条件

- 目标：android13-5.15 GKI（推荐直接使用手机实际能启动的 5.15.225 基线，
  如 ABK/Sailboat 构建工程；本仓库 194 底座的真机验证未完成）。
- 工具链：本项目用 clang 17（`~/tc17`），构建时关闭 LTO/CFI；与 225 发布版
  （clang 14 + ThinLTO + CFI）不同，但移植代码本身不依赖两者。
- 平台配置必须齐全（ABK `build.yml` 的"必要配置"，缺一项都可能卡开机 logo）：
  ```
  CONFIG_SYSVIPC=y
  CONFIG_POSIX_MQUEUE=y
  CONFIG_IPC_NS=y
  CONFIG_PID_NS=y
  CONFIG_DEVTMPFS=y      # 最关键，缺了 init 无法建 /dev，黑屏
  CONFIG_USER_NS=y
  ```
- GKI 的 `CONFIG_MODVERSIONS=y` 下 vermagic 比较会跳过版本号段（本仓库
  `kernel/module.c: same_magic()`），所以 5.15.194/225 内核都能加载手机里
  5.15.78 vermagic 的厂商模块；**版本号差异不是启动障碍，配置才是**。

---

## 3. 内核核心改动（必须原样保留）

### 3.1 `include/trace/hooks/binder.h`

文件头部前置声明处加：

```c
struct rb_node;
```

文件末尾 `#endif` 之前加：

```c
DECLARE_HOOK(android_vh_binder_find_desc,
	TP_PROTO(struct binder_proc *proc, uint32_t *ref_desc,
		struct rb_node *nd_desc, bool *loop),
	TP_ARGS(proc, ref_desc, nd_desc, loop));
DECLARE_HOOK(android_vh_binder_set_desc_bit,
	TP_PROTO(struct binder_proc *proc, uint32_t ref_desc),
	TP_ARGS(proc, ref_desc));
DECLARE_HOOK(android_vh_binder_desc_init,
	TP_PROTO(struct binder_proc *proc),
	TP_ARGS(proc));
```

### 3.2 `drivers/android/binder.c` 三个调用点

1) `binder_get_ref_for_node_olocked()`：加 `bool create_desc = true;`
   并在 `new_ref->data.desc = ...` 之后调用、按结果跳过自建 RB 节点：

```c
	new_ref->data.desc = (node == context->binder_context_mgr_node) ? 0 : 1;
	trace_android_vh_binder_find_desc(proc, &new_ref->data.desc,
		&new_ref->rb_node_desc, &create_desc);
	if (!create_desc)
		goto skip_create_desc;

	...（原有 desc 查找与 rb_link/rb_insert 保持不变）...

skip_create_desc:
	binder_node_lock(node);
```

   语义：OPLUS 的 desc 复用优化在 hook 里自己完成 `rb_link_node` +
   `rb_insert_color` 并置 `*loop=false`，核心不能再插一次；hook 未接管时
   `create_desc` 保持 true，走原有逻辑。

2) `binder_cleanup_ref_olocked()`，两个 `rb_erase` 之后：

```c
	trace_android_vh_binder_set_desc_bit(ref->proc, ref->data.desc);
```

3) `binder_open()`，`filp->private_data = proc;` 之后：

```c
	trace_android_vh_binder_desc_init(proc);
```

（本仓库 binder.c 已有 `CREATE_TRACE_POINTS`，built-in 无需额外导出。）

### 3.3 Kconfig / Makefile 接线

- `drivers/Kconfig`：`endmenu` 之前 `source "drivers/oplus/Kconfig"`
- `drivers/Makefile`：末尾 `obj-y += oplus/`
- `drivers/oplus/Makefile`：
  ```make
  obj-y += sched/
  obj-y += ipc/
  ```
- `sched/Makefile` / `ipc/Makefile` / `sched_assist/Makefile` /
  `eas_opt/Makefile` 见 `tmp/migration/drivers_oplus/` 原样。

注意：`sched_assist/Makefile`、`ipc/Makefile`、`eas_opt/Makefile` 都有
`LINUXINCLUDE += -I$(srctree)/`（源码里有 `<drivers/android/binder_internal.h>`、
`<kernel/sched/sched.h>` 这类包含）。

---

## 4. 配置

`arch/arm64/configs/oplus_ux.fragment`：

```
CONFIG_OPLUS_FEATURE_EAS_OPT=y
CONFIG_OPLUS_FEATURE_FAKE_CAP=y
CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y
CONFIG_OPLUS_CPU_AUDIO_PERF=y
CONFIG_OPLUS_BINDER_STRATEGY=y
CONFIG_OPLUS_BINDER_REF_OPT=y
```

合并方式（本项目 `~/kernel/build_gki.sh`）：

```bash
scripts/kconfig/merge_config.sh -m -O out out/.config \
    "$HOME/kernel/tmp/abk_required.fragment" \
    arch/arm64/configs/oplus_ux.fragment
scripts/config --file out/.config -d LTO_CLANG_FULL -d LTO_CLANG_THIN -d CFI_CLANG
make O=out ARCH=arm64 LLVM=1 olddefconfig
```

其余 OPLUS 功能（DDL / LOADBALANCE / PIPELINE / GROUP_OPT / FRAME_BOOST /
SCHED_SPREAD / LOCKING_STRATEGY / BINDER_TRANS_CTRL）全部保持未启用：
本次只移植了最小 UX 链路；对应源码虽然拷贝了，但相关 Kconfig 默认 n，
且 `OPLUS_BINDER_TRANS_CTRL` 因实现（trans_ctrl.c）未移植，已从 Kconfig 移除。

---

## 5. 迁移步骤

以目标树 `<TREE>` 为例（例如 5.15.225 的 ABK/Sailboat 源码）：

```bash
# 1) 拷贝驱动目录与配置片段
cp -a tmp/migration/drivers_oplus  <TREE>/drivers/oplus
cp    tmp/migration/oplus_ux.fragment <TREE>/arch/arm64/configs/

# 2) 接线
#    drivers/Kconfig  endmenu 前加: source "drivers/oplus/Kconfig"
#    drivers/Makefile 末尾加:       obj-y += oplus/

# 3) binder 钩子（两种方式）
#    a. 若目标树与 194 接近，直接: git -C <TREE> apply tmp/migration/0002-core-integration.patch
#    b. 否则按 §3 手工加 3 处调用点（只有 9 行）

# 4) 配置后编译
scripts/kconfig/merge_config.sh -m -O out out/.config arch/arm64/configs/oplus_ux.fragment
make O=out ARCH=arm64 olddefconfig
make O=out ARCH=arm64 -j$(nproc) Image Image.lz4
```

`tmp/migration/` 内容：

| 文件 | 用途 |
|---|---|
| `0001-oplus-ux-stack.patch` | 完整 commit patch（含 CLAUDE.md/changelog，仅供参考） |
| `0002-core-integration.patch` | 只含 Kconfig/Makefile/binder.c/hooks/fragment，适合直接 apply |
| `drivers_oplus/`、`drivers_oplus.tar.gz` | 驱动源码树（与提交逐字节一致） |
| `oplus_ux.fragment` | 配置片段 |
| `apply_to_tree.sh` | 一键拷贝+接线+尝试打补丁的脚本 |

---

## 6. 移植中已修复的问题（回退任意一条都会复发）

1. **`tracing_mark_write()` 重复定义**：原厂 `sa_common.c` 与 `binder_sched.c`
   各有一份（两个独立 .ko 不冲突），built-in 后重复符号链接失败。
   本提交删除了 `binder_sched.c` 里的定义，统一用 `sa_common.c` 的
   （`sa_common.h` 已有声明）。
2. **`android_rvh_enqueue_task` / `dequeue_task` 注册被 QCOM 宏包住**：
   原代码只在 `CONFIG_OPLUS_SYSTEM_KERNEL_QCOM` 下注册，本树无此配置。
   若不注册，UX 任务的 `ux_entry` 只插不删（/proc ux_task 与 binder 路径仍会插入），
   任务睡眠/迁移后 rb-tree 双挂/损坏，`need_resched_ux()` 可能空指针 panic。
   已改为**无条件注册**（ACK `kernel/sched/core.c` 有调用点）。
3. **init 时默认使能**：`enable_sched_assist(OPLUS_UX_HOOK_MASK)` 原来同样被
   QCOM 宏包住。一加原厂（QCOM）内核就是 init 自动使能的，ColorOS 17 用户态
   不会去写 enable 节点；已改为无条件调用。
4. **`set_im_flag_with_bit()` 越界位号**：`/proc/.../im_flag*`（0666）可传任意
   整数当 bit 下标写内核内存（如 1000 → 对象外 112 字节）。已加
   `im_flag < 0 || im_flag >= IM_FLAG_CLEAR*2` 校验，并把 set 分支改为 `<`。
5. **`proc_im_flag_read()` / `proc_im_flag_app_read()` 缺 `rcu_read_lock`**：
   `find_task_by_vpid()` 后无保护地取 `task`，目标线程退出即 UAF。已补 RCU。
6. **binder `free_proc` 钩子悬空指针/bitmap 泄漏**：`g_ref_enable=0` 时直接
   return；bitmap 分配失败时 `system_server_proc` 不清；kfree 后不置 NULL。
   已改为加锁后无条件清理 `system_server_proc` / `g_free_ref`。
7. 其它已修：`eas_opt` 目录缺 `LINUXINCLUDE`（找不到 `kernel/sched/sched.h`）；
   `sa_fair.c` enqueue/dequeue handler 局部变量按依赖 config 条件声明
   （`-Werror,-Wunused-variable`）；`binder_sysfs.c` proc_ops 的右大括号
   被误放进 `#ifdef CONFIG_COMPAT`。
8. **`sched_assist_locking.c` 目前是空对象**：整个文件在
   `#if IS_ENABLED(CONFIG_LOCKING_PROTECT)` 内，而本树没有该 Kconfig 符号，
   文件编进 `oplus_bsp_sched_assist-y` 但为空。最小 UX 链路不依赖它，
   迁移时保留现状即可；若以后要做锁保护，需要先移植 locking strategy 源。

---

## 7. 构建、刷机与回滚（本次实测流程）

### 构建

`~/kernel/build_gki.sh`：gki_defconfig（或 `~/kernel/tmp/sailboat_base.config`
基线）+ `abk_required.fragment` + `oplus_ux.fragment`，关 LTO/CFI，输出
`out/arch/arm64/boot/Image`、`Image.lz4`。

### 打包 boot（Android boot header v4，kernel-only）

原机 boot 为 header v4、无 ramdisk、空 cmdline。打包：

```bash
python3 ~/tools/mkbootimg_repo/mkbootimg.py --header_version 4 \
    --kernel out/arch/arm64/boot/Image -o boot_new.img
```

打包前用 `unpack_bootimg.py --boot_img <原boot> --format mkbootimg` 对比参数，
确保 header 一致。

### 刷机前必备：完整备份

```bash
adb shell dd if=/dev/block/by-name/boot_a of=/data/local/tmp/boot_a_cur.img bs=1M
adb pull /data/local/tmp/boot_a_cur.img    # 分区 192MB，整份备份
```

### 刷入（两种）

- 系统内：`adb push boot_new.img /data/local/tmp/` 后
  `adb shell dd if=/data/local/tmp/boot_new.img of=/dev/block/by-name/boot_a bs=1M`
- fastboot：`fastboot flash boot_a boot_new.img`（A/B 机型，确认当前槽位
  `getprop ro.boot.slot_suffix`）。

### 回滚（黑屏时唯一手段）

手机黑屏后 adb 不会上线，必须进 fastboot：长按电源 10 秒强制重启，黑屏后
立刻按住**音量下 + 电源**，出现 FASTBOOT 画面后：

```bash
fastboot flash boot_a boot_a_cur.img && fastboot reboot
```

本次备份/回滚完整流程已验证可用（`~/kernel/tmp/restore_boot.sh`）。

---

## 8. 真机验证清单

1. dmesg：`sched assist init succeed`、eas_opt fake_cap init 成功、
   oplus_binder_strategy init 成功；无 oops；受限钩子（rvh）注册无 `-EBUSY`。
2. 节点齐全：
   `/proc/oplus_scheduler/sched_assist/{ux_task,ux_task_app,im_flag,im_flag_app,sched_assist_scene,audio/status}`、
   `/proc/oplus_binder/ux_flag`、`/proc/eas_opt/*`。
3. logcat 3 分钟：原 ROM 的 `binderSetThreadUxFlagByIoctl ... mSharedBinderUxFd=-1`
   （约 508 次/3min）与 `ux_flag`/`im_flag` ENOENT 应消失。
4. 交互时 `cat /proc/oplus_scheduler/sched_assist/ux_task` 有被标记的 tid。
5. `lsmod` 中厂商模块（sched_walt/metis 等）仍正常加载，`scaling_cur_freq` 正常变化。
6. 帧率：`dumpsys gfxinfo` / perfetto 与刷前基线对比。

---

## 9. 本次未完成 / 后续项

- `/dev/sched_boost`：一加16（6.18）由 `oplus_locking_strategy.ko` 创建
  （共享页 + ioctl），公开 5.15 源码没有；手机日志无调用，暂不需要。
- `/proc/<pid>/task/<tid>/ux_state`：ROM 全模块无创建者，疑似 6.18 内核内置，未实现。
- DDL（`sa_ddl.c`）、loadbalance、pipeline、frame_boost、qos_sched、
  task_cpustats 等：源码已拷入，配置未开，验证最小栈后再按需启用。
- **真机启动验证**：194 底座 + 对齐配置仍未通过（黑屏），建议在 225/ABK 基线
  验证；若迁移后仍黑屏，先编一版**不带 OPLUS 的同配置内核**做对照，二分定位。

## 10. 故障排查记录（重要，避免重复踩坑）

| 现象 | 结论 |
|---|---|
| 第一次刷机：无限卡 logo、adb 不上线、diag 无日志、pstore 空 | 镜像用裸 `gki_defconfig`，`CONFIG_DEVTMPFS` 未开，一阶段 init 建不了 `/dev` |
| 拉取 `/data/vendor/diag` 无新 dump | 崩溃发生在用户态之前，diag logger 不会运行；不要指望 diag 记录早期内核挂死 |
| 对齐工作内核配置后仍黑屏 | 排除配置缺失；怀疑底座（194 vs 225）或移植代码，建议对照组二分 |
| 版本号 194 vs 225 | 不是启动障碍：`CONFIG_MODVERSIONS` 下 vermagic 跳过版本段，模块 CRC 走 KMI |
| boot 分区尾部的 `AVBf`（64MiB 处） | 原厂 AVB 残留；当前 bootloader 未强制校验（Sailboat 自定义内核可启动），无需处理 |
