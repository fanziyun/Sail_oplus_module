# Sail OPLUS UX 模块移植说明

本文是 `docs/reference/OPLUS_UX_PORT_GUIDE.md`（原始移植指南）的模块视角版本：
原始指南描述的是把 OPLUS UX 栈**直接提交进内核树**（提交 `8840355ac`）；本模块
把同一套改动封装成 ABK 自定义外部模块，行为等价，但落地方式改为构建期注入。

## 1. 对应关系

| 原始提交里的部分 | 本模块中的位置 |
|---|---|
| `drivers/oplus/`（新增，48 文件） | `files/drivers/oplus/`，由 `setup.sh` 复制到 `$KERNEL_ROOT/common/drivers/oplus` |
| `drivers/Kconfig` / `drivers/Makefile` 接线 | `scripts/wire_drivers_tree.py` |
| `drivers/android/binder.c`（3 个 hook 调用点，9 行） | `scripts/patch_binder_core.py` |
| `include/trace/hooks/binder.h`（`struct rb_node;` + 3 个 `DECLARE_HOOK`） | `scripts/patch_binder_hooks.py` |
| `arch/arm64/configs/oplus_ux.fragment`（6 项） | `before_build` 阶段直接写入 `$DEFCONFIG` |
| `changelog.md` / `CLAUDE.md` | 不属于内核内容，未随模块携带 |

驱动源码与移植提交逐字节一致，包含指南 §6 记录的全部修复（重复符号、
无条件注册 rvh、init 默认使能、`im_flag` 越界校验、RCU、binder `free_proc`
清理、`eas_opt` 头文件路径、`binder_sysfs.c` proc_ops 大括号等）。

## 2. 三个核心调用点

`patch_binder_core.py` 以精确锚点做一次性替换，重复执行不会重复插入：

1) `binder_get_ref_for_node_olocked()`

```c
new_ref->data.desc = (node == context->binder_context_mgr_node) ? 0 : 1;
trace_android_vh_binder_find_desc(proc, &new_ref->data.desc,
	&new_ref->rb_node_desc, &create_desc);
if (!create_desc)
	goto skip_create_desc;
...
skip_create_desc:
	binder_node_lock(node);
```

语义：OPLUS 的 desc 复用优化在 hook 里自行完成 `rb_link_node` +
`rb_insert_color` 并置 `*loop=false`，核心不能再插一次；hook 未接管时
`create_desc` 保持 `true`，走原有逻辑。

2) `binder_cleanup_ref_olocked()`：两个 `rb_erase` 之后

```c
trace_android_vh_binder_set_desc_bit(ref->proc, ref->data.desc);
```

3) `binder_open()`：`filp->private_data = proc;` 之后

```c
trace_android_vh_binder_desc_init(proc);
```

### 3.1 binder 私有事务字段（ColorOS ROM 必需）

`struct binder_transaction` 只有一个 `ANDROID_VENDOR_DATA(1)`，ColorOS 预编译的
millet/binder 栈也用它。实测删除 millet（哪怕只删 `millet_binder.ko`）会导致
卡第一屏，因此不能走删模块的路。模块在 `binder_internal.h` 的
`struct binder_transaction` 末尾追加：

```c
	u64 oplus_binder_data;
```

`binder_sched.c` 中所有 `t->android_vendor_data1` 全部改用
`t->oplus_binder_data`。字段追加在结构体末尾，既有字段偏移不变，预编译模块不受
影响；async UX 功能完整保留。

## 3. 配置

模块只启用最小 UX 链路的 6 项：

```
CONFIG_OPLUS_FEATURE_EAS_OPT=y
CONFIG_OPLUS_FEATURE_FAKE_CAP=y
CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y
CONFIG_OPLUS_CPU_AUDIO_PERF=y
CONFIG_OPLUS_BINDER_STRATEGY=y
CONFIG_OPLUS_BINDER_REF_OPT=y
```

其余 OPLUS 功能保持 `n`。`CONFIG_OPLUS_BINDER_TRANS_CTRL` 因实现
（`trans_ctrl.c`）未移植，已从 Kconfig 移除。

平台侧仍需要 ABK 的“必要配置”齐全（与模块无关）：`CONFIG_DEVTMPFS=y` 最关键，
缺了 init 建不了 `/dev`，表现为卡 logo/黑屏；另有 `SYSVIPC`、`POSIX_MQUEUE`、
`IPC_NS`、`PID_NS`、`USER_NS`。

## 4. 集成步骤（ABK）

```sh
# 1) 启用自定义外部模块
#    .local-build/env.sh:
export USE_CUSTOM_EXTERNAL_MODULES="true"
export CUSTOM_EXTERNAL_MODULES="/abs/path/Sail_oplus_module;after_patch|/abs/path/Sail_oplus_module;before_build"

# 2) 重新播种并构建（改了 knob 必须 --reseed）
./rebuild.sh --reseed --allow-dirty-template

# 3) 构建后确认注入生效
grep -c "CONFIG_OPLUS_FEATURE_SCHED_ASSIST=y" \
  .local-build/workspace/kernel/common/arch/arm64/configs/gki_defconfig
```

阶段对应关系：`after_patch` 在补丁打完后运行，`before_build` 在编译前运行。
两者都会重新安装源码与补丁，确保 ABK 在阶段之间重置树时不会丢失注入。

> **5.15 legacy 构建的配置陷阱**：ABK 在 `before_build` 之后会执行
> `prepare_defconfig_fragment()` —— 它把 `$DEFCONFIG` 与 `$DEFCONFIG.orig`
> 的差异写进 `ksu.fragment`，再用 `.orig` 还原 `$DEFCONFIG`。legacy
> `build/build.sh` 并不消费 `ksu.fragment`（那是 Bazel 的
> `--defconfig_fragment` 参数）。因此模块会把 6 个符号同时写入
> `$DEFCONFIG` 和 `$DEFCONFIG.orig`；只写前者会被静默还原，表现为
> `out/.config` 里 `# CONFIG_OPLUS_... is not set`、`drivers/oplus` 只有
> 8 字节的空 `built-in.a`。

## 5. 构建、刷机与回滚（沿用原始指南实测流程）

构建产物：`out/arch/arm64/boot/Image`、`Image.lz4`。打包 boot（header v4、
kernel-only）：

```bash
python3 ~/tools/mkbootimg_repo/mkbootimg.py --header_version 4 \
    --kernel out/arch/arm64/boot/Image -o boot_new.img
```

刷机前必须整份备份 boot 分区（示例为 192MB）：

```bash
adb shell dd if=/dev/block/by-name/boot_a of=/data/local/tmp/boot_a_cur.img bs=1M
adb pull /data/local/tmp/boot_a_cur.img
```

刷入：`adb push` 后 `dd` 写回，或 `fastboot flash boot_a boot_new.img`（A/B 机型
先确认 `getprop ro.boot.slot_suffix`）。

回滚：黑屏后 adb 不上线，长按电源 10 秒强制重启，黑屏后立刻按住音量下 + 电源
进 FASTBOOT，然后：

```bash
fastboot flash boot_a boot_a_cur.img && fastboot reboot
```

## 6. 真机验证清单

1. dmesg：`sched assist init succeed`、`eas_opt` fake_cap init 成功、
   `oplus_binder_strategy` init 成功；无 oops；rvh 注册无 `-EBUSY`。
2. 节点齐全：`/proc/oplus_scheduler/sched_assist/{ux_task,ux_task_app,im_flag,
   im_flag_app,sched_assist_scene,audio/status}`、`/proc/oplus_binder/ux_flag`、
   `/proc/eas_opt/*`。
3. logcat 3 分钟：原 ROM 的 `binderSetThreadUxFlagByIoctl ...
   mSharedBinderUxFd=-1` 与 `ux_flag`/`im_flag` ENOENT 应消失。
4. 交互时 `cat /proc/oplus_scheduler/sched_assist/ux_task` 有被标记的 tid。
5. `lsmod` 中厂商模块仍正常加载，`scaling_cur_freq` 正常变化。
6. 帧率：`dumpsys gfxinfo` / perfetto 与刷前基线对比。

## 7. 故障排查记录（沿用原始指南）

| 现象 | 结论 |
|---|---|
| 无限卡 logo、adb 不上线、diag 无日志、pstore 空 | 镜像用裸 `gki_defconfig`，`CONFIG_DEVTMPFS` 未开，一阶段 init 建不了 `/dev` |
| 拉取 `/data/vendor/diag` 无新 dump | 崩溃发生在用户态之前，diag logger 不会运行 |
| 对齐工作内核配置后仍黑屏 | 排除配置缺失；怀疑底座（194 vs 225），建议对照组二分 |
| 版本号 194 vs 225 | 不是启动障碍：`CONFIG_MODVERSIONS` 下 vermagic 跳过版本段 |
| boot 分区尾部 `AVBf`（64MiB 处） | 原厂 AVB 残留；当前 bootloader 未强制校验，无需处理 |

## 8. 未完成 / 后续项

- `/dev/sched_boost`：一加 6.18 由 `oplus_locking_strategy.ko` 创建，公开 5.15
  源码没有；手机日志无调用，暂不需要。
- `/proc/<pid>/task/<tid>/ux_state`：ROM 全模块无创建者，未实现。
- DDL / loadbalance / pipeline / frame_boost / qos_sched / task_cpustats：
  源码已随模块携带，但配置未开。
- **真机启动验证**：194 底座 + 对齐配置仍未通过（黑屏）；建议在 225/ABK 基线
  验证，或用不带 OPLUS 的同配置内核做对照。
