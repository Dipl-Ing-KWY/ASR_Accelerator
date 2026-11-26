# P4-006 · Issue #9 领航者流式回放对照

同一份 PCM 的三模式板上配对通过。30 条 partial 和唯一 final 的文本、chunk 和样本边界全部一致。16×16 完成 60 个真实 PL 作业，正常排空和卸载通过。[独立检查结果](raw/independent-check.json)

| 模式 | 首条非空结果 | 输入结束至 final | 输入期间非空 partial | 结束时尚未反映到结果的样本 | Decode 累计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU_ONLY | 1.806 s | 8.340 s | 20 | 95,579 | 26.097 s |
| HYBRID 8×8 | 2.103 s | 15.088 s | 16 | 136,539 | 32.588 s |
| HYBRID 16×16 | 1.953 s | 11.708 s | 18 | 116,059 | 29.184 s |

16×16 比 8×8 的首条结果早 149 ms，尾部积压减少 3.380 s。CPU_ONLY 在本次配对中首条最快、尾部积压最少。投入比较的 PCM 名义长度为 19.114667 s，每种模式一次。

## PL 作业与分段耗时

- 两套 HYBRID 每次 Decode 各执行一次 OUT 和一次 FFN3。16×16 的 `fixture=f6001000 build=f6000010 config=f6000310`、每作业 24 个 work 与 M5 记录吻合，HP0 MM2S、S2MM、M6 三路 IRQ 各增加 1,440。8×8 每作业 96 个 work，三路各增加 5,760。CPU_ONLY 无 HAL 作业。
- 宿主检查分别关联每个 ORT 调用、HAL、M5 作业 ID 和事件发布时间。两份删除 16×16 M5 作业或身份记录的证据副本均被拒绝。[负向检查](raw/negative-check.log)

| 累计阶段 | 8×8 | 16×16 |
| --- | ---: | ---: |
| OUT HAL 提交至输出组装 | 2.679 s | 1.281 s |
| FFN3 HAL 提交至输出组装 | 1.836 s | 0.870 s |
| DMA 准备 + M6 START/MM2S 提交 | 0.146 s | 0.039 s |
| 等待 DMA/M6 完成及状态读回 | 0.865 s | 0.352 s |
| M6 START 至输出握手，按 100 MHz 换算 | 0.322 s | 0.137 s |
| M5 完整输出缓冲检查 | 2.675 s | 1.345 s |

M6 周期窗口覆盖流入、计算和输出握手，与等待阶段重叠。表中各行使用不同层级的边界，不能相加为端到端时间。测试保留输出长度、守卫检查和物理完成检查。

## 实验配置

- 领航者 XC7Z020，ARMv7 Linux `6.12.40-xilinx-g31626ef92ff1`。ORT `intra_op_num_threads=2` 由每次进程启动日志核对。
- 重放同一份 P6-001 板载麦克风 PCM32LE。固定 224 个输入 period，经相同归一化与 48→16 kHz 重采样后，输入 sherpa-onnx 的样本数为 305,835。全部模式逐条比较 partial、final 和样本边界。
- CPU_ONLY 使用原始 Zipformer Small CTC INT8。两套 HYBRID 使用同一改图，仅 `/out/MatMul_quant` 和 `/feed_forward3/out_proj/MatMul_quant` 执行固定投影 Custom Op。各 ARM32 程序只编入对应 M3 表。8×8 使用联合 HP0/HP1 镜像中的 HP0，16×16 使用投影专用 HP0 镜像。
- 首条延迟从回放定时基准计算。尾部积压为唯一 final 的输出时刻减去名义输入结束时刻。回放在识别器完成初始化之后开始。录音来自既有实麦采集，本轮向识别器喂入的是定时文件回放。

## 复现与证据

- 代码基准 `3193c98450300d4c79fd40508d4539dd7106a7bf`。本次工作树文件与冻结候选绑定见 [源码和物料哈希](snapshot.sha256)，板端部署文件见 [包内清单](bundle.sha256)。
- `python scripts/model_preparation/generate_hal_projection_tables.py --navigator-16x16 --bundle build/tests/navigator-16x16-candidate --output build/issue9-streaming/hal_projection_tables.inc`。重复生成得到相同 SHA-256。
- `scripts/build/build_p6_002_navigator_runtime.ps1 -RunId issue9-stream8-r3` 和 `scripts/build/build_p6_002_navigator_runtime.ps1 -RunId issue9-stream16-r3 -HalTable build/issue9-streaming/hal_projection_tables.inc`。PetaLinux 匹配内核使用 `build_p6_002_projection_exec.sh` 分别构建两套模块，命令和输入摘要保存在 `raw/` 中。`python -m unittest discover -s tests/dma/board -p 'test_*.py'` 通过 40 项。
- 板端入口 `sh ./run.sh /tmp/issue9-evidence01 --run-streaming-pair`。宿主入口 `python -X utf8 tests/dma/board/check_p4_006_streaming_pair.py reports/P4-006/20261126-issue9-streaming/raw/board`。
- 板端日志记录了三个进程正常退出、驱动卸载及原 8×8 联合镜像和两个 overlay 恢复。镜像切换报告 OF overlay 属性生命周期警告，已登记 [Issue #10](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/10)。本次覆盖定时回放和普通停机。16×16 与板载麦克风实时并行、重复 overlay 切换和在途故障恢复沿用各自验收项。[板端串口日志](raw/board-run01.log) · [结束板态](raw/board-postrun.log)
