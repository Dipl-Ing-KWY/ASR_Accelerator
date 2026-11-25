# P3-002 Linux staging 驱动与 UAPI 验证

2026-11-24 · M5.S02/S03 · S01 通道选择子项 · `deployable=false`

实现 `asr_staging.ko`，通过 DMAEngine 取得 MM2S/S2MM 通道和实际 DMA device。QUERY、ALLOC、RELEASE 使用定宽 Linux UAPI 草案。分配按页计费并清零，TX 可共享映射，RX 与 aggregate 保持私有。VMA 引用约束显式释放与最后关闭后的回收。ALLOC 锁外复制回执，复制失败时回滚保留的槽和容量。[驱动合同](../../../docs/spec/implementation/M5_P3_002_LINUX_STAGING.md) · [UAPI 草案](../../../ps/include/asr_uapi.h)

| 验收 | 实际结果 |
|---|---|
| 目标 ARM 内核模块 | 以 PetaLinux 2025.2 的 Xilinx Linux `6.12.40-xilinx-g31626ef92ff1` 源码、原配置和 Module.symvers 构建，Kbuild `W=1` 和 MODPOST 通过。ELF32 ARM、内核 vermagic 和本地回读 SHA-256 核验通过 |
| Linux 主机 ABI | Ubuntu 22.04 x86_64 严格 C11 编译，`--abi-only` 执行通过 |
| ARM32 用户态 ABI | Cortex-A9 Linux hard-float 交叉链接通过，C 静态断言核对相同的命令编号、结构大小和字段偏移 |
| 提交主机模型回归 | 从 P1-006 双投影生成的 192 个 work 及生命周期用例复跑通过 |
| 设备运行 | NOT_RUN。待使用带匹配 DMA provider 和 staging 节点的测试设备树，上板运行实际 ioctl、coherent 分配和 VMA smoke |

首次目标内核编译发现 6.12 的 `no_llseek` 接口已移除，改用 `nonseekable_open` 后复跑通过。模块及 ARM 用户态测试二进制保存在 `build/arm/p3_002_linux_staging/`，作为待上板验证的构建产物。[运行清单](manifest.json) · [目标 Kbuild 日志](raw/linux-kbuild.log) · [ARM32 用户态 ELF](raw/armhf-smoke-elf.txt) · [主机模型回归](raw/mock-regression/test.log)

## 复跑

在 Linux 工具链环境中，从项目根目录执行。使用同源内核源码、已配置的内核输出目录及其 Module.symvers，指定新输出目录。

```bash
CROSS_COMPILE=/path/to/arm-amd-linux-gnueabi- \
  bash scripts/build/build_p3_002_staging.sh /path/to/kernel-source /path/to/kernel-output /path/to/new-module-output
gcc -std=c11 -Wall -Wextra -Werror -pedantic -I ps/include \
  tests/dma/board/p3_002_staging_smoke.c -o /tmp/asr-staging-smoke
/tmp/asr-staging-smoke --abi-only
```

板级 smoke 接收 `/dev/asr-staging` 作为参数，要求驱动已绑定、本次测试独占分配活动及可用的两页预算。硬件执行结果由后续 run 保存。本轮仍待验证 CMA 可用容量、运行时内部映射及 provider 移除。完整 P3-002 继续完成 HAL 和固定表 job 的提交边界，真实 DMA 提交、三方完成及停写由 P3-004 验收。
