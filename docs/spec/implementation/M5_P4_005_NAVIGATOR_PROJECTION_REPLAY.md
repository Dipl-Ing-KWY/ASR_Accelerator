# P4-005 Navigator 固定投影系统回放

`deployable=false`。继承 [P3-004 联合探针](M5_P3_004_M6_JOINT_PROBE.md) 的 Simple DMA 资源和恢复顺序，数据通路使用 [P4-004 联合核心](M6_P4_004_PROJECTION_CORE.md)。本回放验收真实 DMA 搬运、M6 调度和 INT32 输出，范围为 P1-006 的两条固定工作。

| 项目 | 固定值 |
|---|---|
| 器件、工作时钟 | `xc7z020clg400-2`，PS FCLK0 100 MHz |
| DMA | 64 位 AXIS，Simple 模式，32 位地址，BTT 16 位，DRE 关闭，DDR 经 HP0 |
| GP0 窗口 | DMA `0x40400000`，M6 `0x43c00000`，GPIO `0x43c10000`，各 64 KiB |
| GIC SPI | MM2S 29，S2MM 30，M6 31，level-high |
| 硬件身份 | GPIO 高位 `0xf6000500`，bit 0 回读局部复位。M6 build/config 来自生成的投影配置 |
| Linux 测试入口 | `asr_projection_replay`，`asr,navigator-projection-replay-v1` |
| 固件路径 | `/lib/firmware/asr/asr-p4005-projection.bin`，向量为 `/lib/firmware/asr/p4_005_projection_replay_v1.bin` |

顶层对 AXI-Lite 的 AWADDR 和 ARADDR 各减一次 M6 物理基址，保留全部地址位。局部 GPIO reset 与系统 peripheral reset 合并后送入同一时钟域的核心。外部 AXI DMA、GPIO 和互连接受各自原有全局复位。M5 确认两方向停止并同步回调后，才操作核心局部复位。复位期间只读 GPIO2 反馈，释放后核对 M6 身份、IRQ、计数和状态。

| 回放 | block / shape / work | 输入 B | 输出 B |
|---|---|---:|---:|
| OUT | 1 / 1 / 0 | 38,920 | 256 |
| FFN3、RETRY | 2 / 1 / 0 | 10,248 | 256 |

向量按 OUT 输入、OUT Golden、FFN3 输入、FFN3 Golden 顺序拼接。来源是通过 P1-006 校验的 schedule、输入包和输出包。内核在执行前验证实际载入的向量 SHA-256。固定运行顺序为 OUT、FFN3、FFN3 无 TX 中止、重新申请 DMA channel 后的 FFN3 重跑、最终停机。每次正常工作先确认 RX armed，再 START，最后提交 MM2S。成功须有同一 epoch 和 tag 的 TX callback、RX callback、M6 DONE，长度匹配，Golden 字节与守卫均正确。失败后重置或释放资源须以停止和同步证据为前提。不能确认停止时保留隔离状态。

离线交付包括系统 BD、综合和布局布线报告、候选 `.bit` 与 `.xsa`、Linux 固件、DT overlay、目标内核的 ARM32 模块、向量和目标验收脚本。验收包绑定这些文件和固定配置的 SHA-256。板上执行时还须留存实际加载和运行身份读回。板上执行、全路径耗时与 G3 独立记录。

系统加载按 P3-004 已验证的 FPGA Manager 与 configfs overlay 流程进行，使用本包独立的固件名和 consumer 节点。准备好板卡后，从核验包根目录执行 `sha256sum -c SHA256SUMS`，并保留加载证据。测试入口读取同目录的 `replay.env` 中的四项预期哈希。

```sh
. ./replay.env
sh ./run_p4_005_projection_replay.sh ./asr_projection_replay.ko \
  /lib/firmware/asr/asr-p4005-projection.bin "$FPGA_SHA256" \
  /lib/firmware/asr/p4_005_projection_replay_v1.bin "$VECTORS_SHA256" \
  "$SOURCE_MANIFEST_SHA256" "$VALIDATION_SHA256" P4005RUN01 --run-projection
```
