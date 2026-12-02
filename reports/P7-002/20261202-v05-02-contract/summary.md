# V05-02 BTT19 接口合同审查

架构审查完成，生产接口冻结待 V05-01 的部署基线。基线为 `a8032cfbe080ceba8645d3e12966170f2e3483f0`。实施、ARM32、整机 route、板测和性能均未执行。接口收口与验收由 [#22](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/22) 跟踪。

## 继承范围

复用 r3 的 M3 组表与生成器、M7 固定组执行器、独立四组 XSim 和 INT64 Golden。历史 XSim 覆盖四组、48 个内部 work、12,288 个 INT32、组末 TLAST 和三个定向异常。历史 100 MHz OOC 的 WNS 为 +0.593 ns，WHS 为 +0.179 ns。这两份证据仍绑定各自的离线快照。[r3 草案](../20261201-u3-int8/btt19-contract-draft.md) · [独立 XSim](../20261202-u3-btt19-verify/summary.md) · [OOC 与生成表](../20261202-u3-btt19-ooc/summary.md)

每个投影由两个固定 M panel 组成，每组 1 FILL 和 11 HIT。OUT 每组 TX 505,952 B，FFN3 每组 TX 133,216 B，各组 RX 12,288 B。每 Decode 共 TX 1,278,336 B、RX 49,152 B。U8 A/动态 Za、S8 B/Zb=0、16×16、INT32、100 MHz 和原 T5 结果顺序沿用历史合同。

## 接口裁决与冻结待办

| 边界 | 审查结论 |
|---|---|
| 外组与内叶 | 公共接口 §3、§4 按 work 定义包、三方完成和 ACK。为 ABI `0x80000004` 明确 profile 例外。外组有一对 DMA 包、一次 START 和一次三方完成/ACK。M6/M7 在组内自主退休 12 个 work，组末向外发布 TLAST/DONE。T5 继续按每 work 解释。 |
| 实际 dispatch | `asr_projection_exec.c` 包含 `asr_m6_joint_probe.c`；现有 ioctl 只接 RUN 0x20 与 Conv1 0x21。M5 owner 落实 BTT19 的 0x22，复用 40 B 定宽 request，再在偏移 40 加 `__u64 cancel_ptr`，总计 48 B。ARM32 静态断言大小、偏移和取消字节表示。HAL 根据匹配的部署身份选路，旧 opcode、DT、profile、ABI 错配均在 DMA 前拒绝。 |
| 作业与发布 | 每投影两个组共用非零 64 位 generation，各组经 LO→HI 重绑。预留 24 个非零 tag，外组为 base 和 base+12，需验证 `base <= 0xffffffe8`。两组均核验并 ACK 后，M5 才可向 HAL 私有 scratch 返回 24,576 B。HAL 检查整作业并重排，ORT 由 RunContext 仲裁唯一发布点。BTT19 失败/取消的成功计数为零。当前 HAL 失败可传递 completed_works，成功计数也早于最终取消检查，须在组路径收口。 |
| 完成与首错 | 每路事件绑定 epoch、generation、group tag、方向和适用的 cookie。完全相同的重复事件幂等，旧身份仅清理旧引用，本组矛盾或硬错误锁存首错，随后补到的成功不能恢复发布。S2MM 实际 LENGTH 在再次编程或复位前读取，须与 M6 外部握手计数及 12,288 B 一致。历史 publication oracle 的错误长度用例不足以证明首错锁存，独立验收需覆盖末组故障后补报成功。 |
| 真实停写与关闭 | 已核对固定 Xilinx provider 源码哈希，IOC/DLY ISR 可启动已挂起下一项，每方向最多一个已提交组。terminate 的返回与 tasklet 同步各自只有软件含义。须证明双通道 RUN=0、RESET=0、HALTED=1，两路 provider 硬 IRQ 和回调、M6 ISR 以及本地域均退休后才回收。缺证据进入 OFFLINE/quarantine，迟到的完整证明只授权清理。HAL 关闭先封闭入口、取消并等在途 ioctl 返回。 |
| 板包与观测 | 现有生产断言及诊断 BD/DT 为 BTT17。BTT19 要绑定 19 位 BTT、Simple/非 Micro、32 位 DMA 地址、8 B 对齐、无 DRE、真实 LENGTH、guard 和 CMA；M5 独占编程。生产前选定实际 START、两路 doorbell 及内叶退休的独立观测点。物理 IRQ 复用 T5 的 GIC HWID 61/62/63 前后差，缺行失败。30 Decode 时每路物理成功 IRQ 目标 120。 |

现行公共合同的受影响条目为 M00-IF-006～013、M00-FR-004/005、M00-TM-001～004/007/201 和 M00-ERR-001，涉及 M3 表与生成物、M5 所有权、M6/M7 退役及 M4 发布。[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md) · [执行器](../../../ps/driver/asr_m6_joint_probe.c) · [UAPI](../../../ps/include/asr_projection_exec_uapi.h) · [HAL](../../../ps/pl_hal/linux_projection_backend.cc) · [T5 物理 IRQ 解析](../../../tests/dma/board/check_t5_streaming_pair.py)

两路 provider 的同步顺序先封闭提交与硬件事件源，再同步实际 Linux IRQ，随后同步 tasklet 和回调，复查停止与待处理状态。M6 单独 mask、排空与 ACK。provider 调用可能阻塞，监督者须在限时到达时独立发布 OFFLINE 并保留引用，限值待量测。同 fd 恢复依赖限时内的完整证明。[既有 OF IRQ 映射与同步路径](../../../ps/driver/asr_audio_sg_probe.c)

实施与独立验证共用 profile/接口、Golden 和部署 manifest。FAST_DEV 首选真实四组全部 INT32、BTT/IRQ/组尾边界、一次正常停机及一个受控末组失败或取消的零发布检查。全面事件排列、同 fd 恢复、首中末故障与背压留到集中验证。[审查清单](manifest.json)
