# Navigator 16×16 双投影上板准备

候选采用 16×16 混合 DSP/LUT 阵列与串行装载 M7。模型只替换 OUT 和 FFN3，复用 ID 1 与 2，单独生成 16×16 PS 路由、M6 ROM 和 DMA profile。候选状态为 `deployable=false`，实板验收顺序为 8×8 在先，16×16 数值回放及加速验证在后。[接口与执行顺序](../../../docs/spec/implementation/M5_NAVIGATOR_16X16_REPLAY_CANDIDATE.md)

| 检查 | 结果 |
|---|---|
| 改图、权重路由与 Host ORT | 原图 75 项输出，两次执行逐项一致。两节点的真实 TX 字节一致。错误权重、越界 ID 和缺少 ID 均被拒绝。[命令与结果](../../../build/tests/navigator-16x16-host/results.json) |
| 独立软件参考 | 从原始 ONNX 权重和 P1-005 激活重算 INT64，对比 OUT 与 FFN3 共 48 个 work 的逻辑结果、TX 包、RX Golden 与 copy plan。[证据](../20261126-array16-independent-verification/software-final/software_result.json) |
| 联合 RTL | OUT_0 与 FFN3_0 的 1,024 字节 RX、背压、计数、IRQ、提前 TLAST 错误、复位恢复及 ABORT 抑制通过。[快照、命令与结果](../20261126-array16-independent-verification/final-r5/software_result.json) |
| 8×8 离线回归 | 物理寄存器地址及复位桥接、可靠输出、中止与错误路径通过。Overlap 模式实际执行了整 tile 与边界用例。回放包及检查器兼容旧配置。[物理桥仿真](legacy-8x8-board-wrapper/simulation.log) · [Overlap 仿真](legacy-8x8-overlap/simulation.log) |
| ARM32 模块、向量与设备树 | 目标 PetaLinux 内核以 `ARCH=arm W=1` 交叉编译通过，生成 ARM EABI5 模块。固件向量 100,368 字节，DTS/DTBO、板级 Tcl 和 C 头文件选择 17 位 BTT。板上日志检查器以 8×8 和 16×16 样本核对正、负例。[模块构建](raw/module-build.log) · [向量清单](../../../build/board/navigator-16x16-vectors-verified/projection_replay_vectors.json) |
| XC7Z020 整机实现 | Vivado 2025.2，`xc7z020clg400-2`，FCLK0 100 MHz。WNS +0.106 ns、WHS +0.053 ns，TNS 与 THS 均为 0。整机占用 16,500 LUT、11,776 FF、192 DSP、4 RAMB36 与 4 RAMB18。[时序](raw/implemented_timing.rpt) · [占用](raw/implemented_utilization.rpt) · [构建日志](raw/system.log) |
| 上板核验包 | 36,229 条需布线网络全部完成，路由与生成 bitstream 的 DRC 均为零错误。重新打开 routed DCP 核对时序后生成带候选身份的 bitstream，Bootgen 生成 Linux 固件。XSA 的 17 位 BTT、GP0/HP0、FCLK0 和 IRQ 已核对。包内文件全部通过 `sha256sum -c`。[路由](raw/route_status.rpt) · [重开 DCP](raw/stamp.log) · [核验包](../../../artifacts/navigator-16x16-projection-replay-20261126.tar.gz) · [清单](../../../artifacts/navigator-16x16-projection-replay-20261126/manifest.json) |
| 真实板测与加速 | 未执行。先完成所选 8×8 实板验证并留存性能基准。16×16 上板分别记录双投影回放、完整 48 个 work、改图连接 Linux 后端和性能对照。 |

候选 manifest 的 SHA-256 为 `d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde`。所有方案均采用冻结的同一原始模型。RTL 首次联合仿真在第 32 个 AXIS beat 发现读地址回卷。修复配对地址宽度并重新执行独立回放后已通过。

核验压缩包 SHA-256 为 `db4ed7466327b24b66354cd8102d823d517401353205ff411ffaf924417b0f76`。改图和完整工作表单独保存在 [离线候选目录](../../../build/tests/navigator-16x16-candidate/manifest.json)。
