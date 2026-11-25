# P1-003 ARM32 构建与 ABI 复核

**状态 `BUILD_PASS`。** 构建、交叉链接与 ELF 检查均返回 0。ARM32 执行 `BLOCKED`，板卡和目标 rootfs 暂不可访问。覆盖 M4.S02、M4.S05 和 T-RUNTIME-01 的交叉构建子项。[构建记录](build_manifest.json) · [交叉链接命令与哈希](commands.json)

使用 Vivado 2025.2 附带的 GCC 13.4.0 和其 Cortex-A9 sysroot，目标选项为 `-mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard`。带注册补丁的 sherpa-onnx v1.12.40 链接锁定的 ONNX Runtime 1.24.4 ARM SDK，ORT C API 为 24。[来源锁](../../../configs/toolchains/p1_003_runtime_sources.json)

| 产物 | ELF 检查与版本需求 |
|---|---|
| `libsherpa-onnx-c-api.so` | ELF32、ARMv7、EABI5 hard-float。最高导入版本 `GLIBC_2.38`、`GLIBCXX_3.4.32`、`CXXABI_1.3.13`。当前构建关闭 RPATH，无 Windows 主机路径 |
| `libonnxruntime.so` | ELF32、ARMv7、NEON、EABI5 hard-float。最高导入版本 `GLIBC_2.34`、`GLIBCXX_3.4.29`、`CXXABI_1.3.11` |
| `sherpa_probe_arm`、`test_add_one_arm` | ELF32、ARMv7、EABI5 hard-float，解释器 `/lib/ld-linux-armhf.so.3`。分别链接带补丁的 sherpa C API 与固定 ORT SDK |

Linux 运行库在 `build/host/p1_arm_final/runtime/`，两个执行程序和 `readelf` 原始输出在本 run 的 `raw/`。发行版、BSP、rootfs 动态加载器及符号版本在板卡恢复后核对。若 rootfs 缺少上述符号，按实际目标 sysroot 重建。板上复跑步骤和现有 Windows 执行证据见[开发与验证入口](../../../docs/verification/P1_003_RUNTIME_SMOKE.md)。
