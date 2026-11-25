# P2-003 音频前处理主机验收

**结论：** M2.S01–S06 的合成主机子项通过；P2-003 的 ARM32、真实模型特征配置和板级联合验收仍为 `NOT_RUN`。本次 profile 为 `deployable=false`，不代表生产音频参数已冻结。

## 依据与分工

- 共同规格：[AUDIO_IMPLEMENTATION_HANDOFF v0.3](../../../docs/spec/implementation/AUDIO_IMPLEMENTATION_HANDOFF.md)，SHA-256 `bf76c7cf240d3265a57fab1144667dd5ae10f0a5f74937754d64078956eaf2e0`；上位合同见 [M2 规格](../../../docs/spec/02_AUDIO_PREPROCESSING.md)与[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md)。
- 功能开发子 Agent 交付 `ps/app/audio/{wave_queue,audio_epoch_coordinator,feature_contract,audio_frontend}.{h,cc}`，复用现有 `period_ingest`、`pcm_normalizer`、`stream_resampler` 与固定版本 sherpa-onnx resampler。
- 独立验证子 Agent 交付 `tests/ps_only/preprocessing/test_*.cpp` 与[统一 runner](../../../scripts/verification/run_audio_preprocessing_tests.py)。模块负责 Agent 审核争议、复跑并形成本文。runner SHA-256 `0675b2e96617675bfea44a5a6bae3c1e703b9ba3b8646393ba8a4eb54d918747`。

## 独立复跑

在 `D:\Github_Project\ASR_Accelerator` 执行：

```powershell
python scripts/verification/run_audio_preprocessing_tests.py --run-id 20261118-preprocessing-host
```

退出码 `0`。环境为 Windows x86_64、Python 3.11.5、llvm-mingw clang++ 22.1.8，C++11、`-pthread -static`。合成 profile SHA-256 为 `14fc41bd5c553a59d903ded614bd88bd2678dc2856173a1c013dc0a78a7d657d`，参数 Fin=48000、Fout=16000、cutoff=7600 Hz、num_zeros=6、PCM W=24。完整命令、各源文件 hash、14 个编译/执行步骤的退出码及日志见 [manifest](manifest.json)。七组测试均 `PASS`，二进制仅存 `build/tests/audio_preprocessing_20261118-preprocessing-host/`。

| 范围 | 测试与结果 |
|---|---|
| M2.S01 / M02-TM-002 / T-PRE-02/03 | [PeriodIngest](period_ingest_test.stdout.txt)：连续身份、独立复制、lease 恰归还一次及失败原子性，通过。 |
| M2.S02 / M02-NUM-001 / T-PRE-01 | [PcmNormalizer](pcm_normalizer_test.stdout.txt)：W=1–32 边界、未对齐小端输入、符号扩展和错误原子性，通过。 |
| M2.S03 / M02-NUM-002 / T-PRE-01/03 | [StreamResampler](stream_resampler_test.stdout.txt)：任意切块、短/空 EOF、Reset 丢尾、参数负例及独立 sinc 参考，通过。 |
| M2.S04 / M02-TM-003/004/005 / T-PRE-02/03 | [WaveQueue](wave_queue_test.stdout.txt)：双容量、等待/超时、旧 lease、满队列 RESET、EOF 顺序及 Close 唤醒，通过。 |
| M2.S05 / M02-TM-004、M02-FR-002 / T-PRE-03 | [EpochCoordinator](epoch_coordinator_test.stdout.txt)：ACK/停写两种顺序、READY 门控、旧身份、重复事件及 EOF/RESET 优先级，通过。 |
| M2.S06 / M02-IF-001 / T-PRE-01 | [FeatureContract](feature_contract_test.stdout.txt)：规范化实际 Hz、Nyquist 范围、必填身份字段及逐字段精确匹配，通过；未读取真实 sherpa adapter 生效值。 |
| M2.S01–S05 组合 / M02-FR-001、M02-TM-002–005 / T-PRE-01/02/03 | [AudioFrontend](audio_frontend_test.stdout.txt)：97 个 PCM32LE 样本分 5 个不等长 period，经连续重采样、分块、EOF 的索引与总数正确；double sinc 最大绝对误差 `1.19209e-07`，并覆盖失败请求身份、全 epoch RESET、EOF 到期 ABORT。 |

根端还用实际 XSim AXIS fire 导出的 PCM 做了跨 M1/M2 桥接复跑，见 [P2-004 最终桥接报告](../../P2-004/20261118-host-bridge-final/summary.md)。M1 的独立叶子回归见 [P2-002 manifest](../../P2-002/20261118-m1-leaf-r2/manifest.json)。这些证据与本次 M2 合成主机测试分开记录。

## 审核与裁定

1. **实现问题：** WaveQueue 在样本预算已满而仍有空块槽时，旧 `PushDataUntil` 谓词立即成立，生产者持锁忙循环。旧版最小复现见 [修复前日志](raw/queue_budget_before.log)与[激励](raw/check_queue_budget.cpp)；改为同时检查样本/块槽容量和 epoch/EOF/Close 后，[修复后日志](raw/queue_budget_after.log)与正式 S04 用例均通过。旧 producer 在 RESET/新 Bind 后返回 stale；复用 `AudioEvent` 时旧 lease 在锁外释放。
2. **实现问题：** EOF 尾 DATA 等待到期必须发显式 ABORT；`AudioFrontend` 已把超时升级为 ABORT，正式组合用例验证旧 DATA 清理、无旧 EOF。失败请求的 `old_epoch` 在处理 period/EOF 前校验，错误身份不推进 resampler。
3. **规格澄清：** v0.3 明确 S03 对上游 float/double window tick floor 不一致的参数返回 `kUnsupported`；S05 后续绑定的 epoch/generation 严格递增；S06 使用已规范化的实际 Hz，要求 `0<=low<high<=Fs/2` 与三个非空策略/身份字段。S03 的独立边界证据见 [日志](raw/check_resampler_20261118.log)。
4. **验证脚本问题：** 初版测试把配置后的首条 seq=0 误判为重复、把 double 参考误作逐位 oracle、把同身份重复 ACK/停写误判为 stale，并在正常 EOF 排空时把 EOF 误判为错误。已依 v0.3 修正预期。初版 runner 的 Windows 子进程缺 llvm-mingw DLL，测试进程返回 `0xc0000135`；加入静态链接和工具链 PATH 后 14 步全通过。此类失败没有分派给功能实现修改。

## 仍待完成

- `NOT_RUN`：ARM32 Linux 交叉构建和目标机运行；真实 ES8388/MIC→DMA period、实板时钟/有效位宽；板卡当前不可访问。
- `NOT_RUN`：固定模型与 sherpa adapter 的真实 Fbank 生效配置对照、生产采样率/截止频率/尾策略冻结；模型分析与 M4 集成尚未完成。
- `NOT_RUN`：分配失败注入、最大尺寸压力、长稳和真实性能测量。合成主机通过不关闭 P2-003 整项或 G1 Gate。
