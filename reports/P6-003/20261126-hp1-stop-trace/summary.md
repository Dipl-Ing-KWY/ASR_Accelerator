# P6-003 HP1 停采诊断首轮验证

基线 `3193c98450300d4c79fd40508d4539dd7106a7bf`。按 [P6-003](../../../docs/AGENT_DEVELOPMENT_PLAN.md#p6-003-下一项开发任务--hp1-在途停止与恢复) 为有限实麦 probe 增加停止分阶段日志，并为延迟停机用例增加日志验收。关联 M05-ERR-001/002、T-DMA-04 和 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)。

核对 Xilinx Linux `31626ef92ff1` 的 `drivers/dma/xilinx/xilinx_dma.c`，SHA-256 为 `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`，与板测构建脚本一致。该 provider 的 terminate 依次调用 halt、reset 和描述符清理，返回 0 即使内部 halt 或 reset 失败。因此继续要求原有 DMA 寄存器与同步证据。`provider_terminate` 与两个回调同步位置现能分别识别。阶段及实板判据见 [诊断合同](../../../docs/spec/implementation/M5_P6_003_HP1_STOP_TRACE.md)。

| 验证 | 结果 |
|---|---|
| `tests/dma/board` Python 检查器 | 41 项通过，含新增的阶段序列检查。完整投影模块的 3 项测试需单独准备冻结 8×8 参考包，本轮未执行。 |
| `run_p2_004_mic_session_tests.py`、`run_p3_005_audio_period_tests.py` | GCC 14.2 主机测试通过，覆盖取消、到期 OFFLINE、SG 资源归属和部分停机证据。 |
| `run_audio_sg_source_rtl.py`、`run_audio_finite_capture_rtl.py` | Icarus 12.0 仿真通过，覆盖停止、背压及 ABORT 与待交付 beat。合成配置 `deployable=false`。 |
| ARM32 Kbuild | 同一 Xilinx 内核源码、`xilinx_zynq_defconfig`、GCC 14.2，`ARCH=arm W=1 asr_mic_live_probe.o` 通过，生成 ARM EABI5 对象。实际 PetaLinux 配置下的模块链接和加载待验证。 |
| 领航者板测 | 云工作区无可用板卡串口。延迟停机实板复跑、即时停机、独立超期监督及 G4 仍待验。 |

编译输入 `asr_mic_live_probe.c` 的 SHA-256 为 `135b4e721ef2899ce90628648b1313675c207d414a1551b425d1eb3df071a82c`，本次生成的 ARM 对象为 `e4ba43b79489e51fc148d6f35e0c169a40778fb87906bfd00699fbb52bcef66f`。
