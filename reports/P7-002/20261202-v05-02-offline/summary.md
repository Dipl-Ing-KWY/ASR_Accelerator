# V05-02 BTT19 固定组离线集成

基线为 `e2e8721a416dc73423670dadd07879311f0c0915`。按用户安排，V05-01 板基线和 V05-02 板级验证集中到后续。BTT19 v1.0 开发接口已冻结，候选 `deployable=false`。[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md#v05-02-btt19-固定组开发候选-v10) · [架构审查](../20261202-v05-02-contract/summary.md) · [#22](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/22)

## 开发结果

- M3 复用 r3 的四组表与 M6/M7 生成流程。显式 `--v05-platform` 联合生成 ARM32 C 头、M6/M7 包、T5 ROM、BTT19 DT、BD 配置及哈希。BTT19 选用现有 HP0 Simple DMA 的 64 位流与 32 位地址，无 DRE，FCLK0 由 Linux 指派 100 MHz。HDL 固定组核心沿用 r3，增加 PS/PL 板壳和独立候选构建参数。
- M5/HAL 以 `ASR_BTT19_GROUP_EXEC` 选择 48 B 的 ioctl 0x22。M5 验证设备与两组长度/偏移，每节点两组使用同一 generation 和相距 12 的外层 tag。两方向各保留一个组缓冲，S2MM arm 后 START、再提交 MM2S。三方收齐后对照实际 S2MM LENGTH、M6 字节、身份和 guard，等实际两路 provider IRQ、回调及 M6 IRQ 退役，再 ACK 并聚合私有结果。两组成功后向 HAL 一次返回 24,576 B，HAL 完成重排和取消检查后才返回整投影。
- M5 出错时撤销作业，协调 ABORT、DMA 停写、本地复位和恢复监督。停止证据缺失则进入 OFFLINE 并保留在途资源。补到的完整证明仅允许清理。HAL 错误或取消返回零有效输出和零成功计数。ARM32 的数值检查工具从独立 U0a TX/Golden 读取 OUT 和 FFN3，在同一 fd 比对全部 12,288 个 INT32。

## 离线证据

| 项目 | 本轮结果 |
|---|---|
| r3 冻结四组、同源表、设备树 | 使用哈希匹配的 r3 输入重生成，独立对照四组 selector、字节和偏移。DTC 编译通过。 |
| 当前源 RTL | Vivado 2025.2 XSim 通过四组、48 work、12,288 个 INT32，TX/RX 1,278,336/49,152 B，外部 DONE 4 次。已有坏 TKEEP、TLAST 后多一拍及输出背压取消三个定向用例通过。 |
| 独立发布判据 | 两组正常可发布。首组已进入私有 staging 时，末组短 RX 锁存首错，随后补到正确事件也无法 ACK 或发布。完全相同的重复事件幂等。此项验证参考判据。 |
| ARM32 | BTT19/T5 HAL 严格交叉编译，数值检查器链接为 ARMv7 hard-float ELF。C/C++ 分别核对 ioctl 号、布局、取消标记大小与表示。 |
| M5 内核模块 | 本地审计副本缺少完整的固定目标 kernel-source/Kbuild 输出，入口在 Makefile 预检停止。需用对应 Linux 构建环境编译实际模块并执行生产发布/停机路径检查。 |
| XC7Z020 整机实现 | Vivado 2025.2 完成综合和布线。FCLK0 约束 10 ns，WNS +0.329 ns、WHS +0.043 ns，TNS/THS 均为 0。35,947 个可布线网络全部布通，0 个无约束内部端点。使用 15,593 LUT、11,336 FF、20 RAMB36、4 RAMB18、192 DSP。DRC 为 0 错误、209 条警告和 4 条 advisory，原始报告保留规则分布。 |
| GitHub 离线 CI | `5e5bf85` 的 PS、RTL、综合三个作业通过。 |
| 实板与性能 | DEFERRED。统一核对实际 FCLK0、provider、CMA、实际 BTT、内部 leaf 退休观测、三路物理 IRQ、完整发布、正常停机与同输入 T5 配对。 |

Vivado 导出了 bitstream 和 XSA。XSA 回读确认 BTT19、Simple 非 Micro、两路无 DRE、64 位 AXIS 和 32 位 DMA 地址。两份本地产物及 routed checkpoint 的路径和 SHA-256 已记录。[验证清单](manifest.json) · [整机实现报告](raw/implemented-reports.tar.gz) · [XSA 回读](raw/xsa-dma-check.json) · [独立 XSim](raw/xsim.log) · [同源产物对照](raw/generated-profile-ledger-check.log) · [独立发布判据](raw/first-error-oracle.log) · [GitHub 离线 CI](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/actions/runs/46884633840)

## 复跑与板验交接

在仓库根执行以下命令。从核验包解出冻结的 T5/BTT17 输入，逐文件哈希已登记在 manifest。[r3 输入核验包](raw/r3-build-inputs.tar.gz)

```bash
mkdir -p build/btt19-inputs
tar -xzf reports/P7-002/20261202-v05-02-offline/raw/r3-build-inputs.tar.gz -C build/btt19-inputs
python scripts/model_preparation/generate_u3_btt19_group_profile.py --v05-platform \
  --t5-profile build/btt19-inputs/t5/control_profile.json \
  --u3-control-pkg build/btt19-inputs/btt17/m6_control_params_pkg.sv \
  --t5-reference-constants build/btt19-inputs/t5/generated/p1006_reference_constants.sv \
  --out build/btt19-profile
dtc -@ -I dts -O dtb -o build/btt19-profile/navigator-u3-btt19-test.dtbo \
  build/btt19-profile/navigator-u3-btt19-test.dtso
python tests/dma/v05_02_publication_oracle.py
```

整机构建使用 `build_navigator_u3_group_board_refine.tcl` 的 `--btt19` 模式及核验包内的 `validated-bd/navigator_ps.bd`。生成 M5 时设置 `ASR_BTT19_GROUP_EXEC=1`，用 `build_p6_002_projection_exec.sh` 输入 BTT19 的 `control/`、平台目录及核验包的 `t5/`。ARM32 运行时通过 `build_p6_002_navigator_runtime.ps1 -Btt19Profile <platform-dir> -HalTable <T5-table>` 选择相同组表。

板包在统一板验前绑定整机 bitstream/XSA、DTBO、M5/HAL、模型和 Golden。provider 绑定后、运行数值检查前，先执行 `sh tests/dma/board/check_navigator_t5_fclk100.sh --btt19` 读取实际 SLCR 时钟和 live DT。数值检查器使用 U0a 的紧凑输入和 tile-major Golden。独立采集实际 IRQ，首选每路 4 IRQ/Decode 和代表性固定录音反序配对。退出需采集驱动的停写、清理和卸载证据。首次停写读回失败后独立采集迟证明及解封清理仍待实现。完整故障矩阵保存在 deferred_tests。[U0a 数值输入](../../P7-001/20261201-u2-t5-byte-02/oracle) · [#20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20) · [#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)
