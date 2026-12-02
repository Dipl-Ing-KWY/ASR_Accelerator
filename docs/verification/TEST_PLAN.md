# Verification & Acceptance Test Plan

> v0.5 · 2026-11-21 · 执行状态见子模块追踪及各报告，整项验收按各测试的完整范围判定。

导航：[总体设计](../OVERALL_DESIGN.md) · [公共接口](../spec/00_INTERFACE_CONTRACT.md) · [性能基准](PERFORMANCE_BENCHMARK.md) · [架构决策与 TBD](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 验证层次与判定规则

**执行阶段说明（2026-12-02）：** 当前采用 [FAST_DEV 开发验证](../DEVELOPMENT_PLAN_V0.6.md#6-fast_dev-验证与-agent-协作)（继承 v0.5），各活动任务只需代表性核心功能、直接相关关键保护和性能筛选。下文完整用例矩阵与 Gate 是后续 QUALIFICATION/正式验收依据，不是当前每个任务的执行清单。未覆盖的子项登记 deferred_tests，完整 Test ID 不因部分通过而标 PASS；DEV_DONE 属任务状态而非完整测试结果。用户另行安排集中验证前不自动执行大规模随机、边界、故障、长时和全量回归，不降低行为合同、真实板部署安全及正式门槛。

测试必须分别证明模型语义、图变换、软件接口、DMA 生命周期、RTL 协议、板级采集和端到端结果。单算子通过不能代替 ASR/CER 验收；PL DONE 不能代替 DMA 完成；CPU Reference 通过不能证明 ARM32 构建或板上吞吐。

每个用例记录 `test_id, requirement_ids, spec_version, build/manifest_hash, environment, seed, input_hash, expected, actual, status, artifact_paths`。状态仅为 NOT_RUN / BLOCKED / PASS / FAIL；没有阈值或证据的测试不得标 PASS。精确协议/字节匹配要求不使用数值容差；近似数值、质量与性能门槛先关闭 TBD-08/09。

测试数据与未来运行报告建议位于项目内 `tests/` 和 `reports/<run_id>/`，本次未创建这些执行产物。保存命令、退出码、版本清单、原始结果及错误日志，不能只保存截图或汇总百分比。

## 2. Golden 链与输入覆盖

1. 原始模型在 PC 的输出/状态/文本建立模型 Reference；原模型与数据均固定 hash。
2. 改图模型使用 CPU Reference Custom Op，排除图转换和边界定义错误。
3. M3 生成真实边界向量与独立整数/浮点参考；M8 RTL、M7 数据流、板级输出分别比较。
4. ARM32 CPU_ONLY 与 CUSTOM_REF 分别运行；允许平台浮点差异只能按预先约定阈值解释。
5. HYBRID 与相同输入的 CPU_ONLY/CUSTOM_REF 比较，最终评估 logits、Streaming State、文本、CER 和稳定性。

数据集包含 AISHELL-1 Test，扩展 WenetSpeech 的使用/版本待定，以及板载 MIC 近场/远场/噪声录音。标准集清单、文本规范化、样本数、音频时长、许可/获取方式 TBD-08；不得把训练/调优语料混入最终验收而不披露。

## 3. 用例矩阵

下表“步骤/通过条件”是实现后要执行的验收，不是已得到的结果。

| ID / 层次 | 追踪要求 | 前置与关键步骤 | 通过条件 |
|---|---|---|---|
| T-ARCH-01 / Review+Board | M00-FR-001、M00-IF-001、M00-FR-002、M06-FR-001 | 核对板卡/DDR/ARM32 身份、BD/DT 的 GP/HP/独立 DMA/reset 连接、寄存器 owner；查询 build/config ID | 目标与配置一致；DMA 只有 M5 一个控制主体；M6 无未定义 DDR/DMA 控制路径；未核对项保留 TBD |
| T-MODEL-01 / PC | M03-IF-001、M03-FR-001、M03-IF-002、M03-NUM-001、M03-IF-003、M00-IF-005、M00-IF-006、M00-NUM-001、M00-IF-007 | 获取固定模型；导出图/量化/状态；跑首/中/尾 chunk trace | 所有实际边界、动态维度、量化来源可解释；manifest 无部署必填 TBD；未知项阻止出包 |
| T-MODEL-02 / PC | M03-IF-004、M03-IF-005、M03-FR-002 | 原图 vs 改图 CPU Reference；pack/unpack round-trip；跨 chunk 状态比较 | 布局往返精确，整数路径逐元素相同，浮点/模型阈值按 TBD-08；原始文件 hash 未变 |
| T-AUDIO-01 / RTL | M01-IF-002、M01-TM-001、M01-TM-002、M01-TM-003、M00-IF-002、M00-TM-004、M00-TM-005 | I²S BFM 输入正负极值、左右不同样本、位边界；随机 AXIS stall/异相时钟 | 每样本/声道/符号正确；P 个握手一个 TLAST；stall 数据稳定；CDC 无丢重采样 |
| T-AUDIO-02 / Board | M01-IF-001、M01-TM-002、M01-ERR-001 | 核对 MIC/时钟/配置；录音转 WAV；已知信号与静音；并发运行推理 | 格式/采样数/时长正确；规定负载和时长内零丢样；质量/频率容差按 TBD-03/08/09 |
| T-AUDIO-03 / RTL+Board | M01-TM-003、M01-ERR-001、M00-ERR-003 | 断时钟、I²C 错、FIFO 满、半 period stop/reset、重复启停 | 故障可观测；错误段不伪装连续；旧数据不进入新 epoch |
| T-PRE-01 / PC+ARM | M02-FR-001、M02-NUM-001、M02-NUM-002、M02-IF-001、M02-IF-002、M00-FR-003 | 同一 PCM 整段/随机切块；静音/脉冲/扫频/短输入/EOF；dump 重采样与 Fbank | 输出计数、时间映射及特征在固定容差内一致；没有重复重采样/Fbank |
| T-PRE-02 / Host+ARM | M02-TM-001、M02-ERR-001、M00-IF-003、M00-IF-004 | 队列满、sequence 跳变、epoch 切换、停止唤醒、period 立即重用 | 无悬空 DMA 引用；discontinuity 清相关状态；队列有界、停止无死锁 |
| T-RUNTIME-01 / ARM | M04-FR-001、M04-IF-001、M04-TM-001、M04-IF-002、M04-IF-003、M00-IF-008 | 固定 toolchain；最小 Custom Op 执行；CPU_ONLY/CUSTOM_REF/HYBRID 初始化；错版本注入 | ARM32 ABI 和注册点证据齐；错 hash/shape/ABI 在 DMA 前拒绝；资源逆序释放 |
| T-RUNTIME-02 / ARM | M04-TM-002、M04-TM-003、M04-FR-002、M04-ERR-001 | intra-op 1/2；长短流、尾部 flush、reset、重复建销流、Custom Op 失败 | 同一 stream 单所有者，状态顺序正确；错误不继续污染流；阻塞/退出无死锁 |
| T-DMA-01 / RTL+Board | M05-FR-001、M05-IF-001、M05-FR-002、M05-TM-001、M05-IF-002、M05-TM-002、M05-TM-003、M00-IF-010、M00-IF-011、M00-TM-001、M00-IF-012、M00-IF-013 | DDR→PL loopback→DDR；最小/尾 beat/上限附近/非对齐/零长/非法 handle/溢出长度 | 合法数据逐字节一致；非法请求拒绝；长度和所有权检查有效；无旧数据 |
| T-DMA-02 / Driver+Board | M05-ERR-001、M05-ERR-002、M00-TM-003、M00-ERR-001、M00-ERR-002 | 在各阶段注入 DMA 错/timeout/cancel；close/mmap 生命周期；晚到/重复 IRQ | 三方联合完成；终止/回调同步后才回收；无法停机时 OFFLINE；每任务唯一终态 |
| T-DMA-03 / Board | M05-TM-004、M05-ERR-001、M02-TM-001 | 音频 SG ring 暂停消费、描述符耗尽、同时加速 DMA 压力；反复停启 | CPU_OWNED period 不被覆写；溢出可观测；可用运行条件内连续；旧 epoch 回调丢弃 |
| T-CTRL-01 / RTL | M06-IF-001、M06-IF-002、M06-TM-001 | AXI AW/W 分离/乱序、R/B 背压、WSTRB、非法地址、busy 写/START、读计数 | AXI 合规；配置不撕裂；非法访问不破坏当前 work；计数快照一致 |
| T-CTRL-02 / RTL | M06-IF-002、M06-TM-002、M06-ERR-001、M06-ERR-002 | DONE/ERROR/ABORT、IRQ mask/W1C 同周期事件、各状态 reset | IRQ 不丢；sticky 清除语义正确；输出末 beat 握手前不 DONE；复位无旧终态 |
| T-DATA-01 / RTL | M07-FR-001、M07-IF-001、M07-ERR-001、M07-NUM-001、M07-TM-001、M07-FR-002、M07-NUM-002、M00-FR-004、M00-IF-009、M00-FR-005 | M8 stub；索引标记 Tensor；多 K 分片/非整 Tile/段 padding；随机输入输出 stall | 位置/次数/byte stream 与独立 packer 完全一致；无越界、bank 冲突或死锁 |
| T-DATA-02 / RTL | M07-ERR-001、M07-TM-002、M00-TM-004、M00-TM-005 | 短长包、错误/缺失 TLAST、TKEEP 空洞、reset/abort 后新 work | 错误分类和字节计数正确；不得发布成功输出；旧 partial sum/FIFO 不复用 |
| T-COMPUTE-01 / Reference+RTL | M08-IF-001、M08-NUM-001、M08-NUM-002、M08-NUM-003、M08-NUM-004、M08-NUM-005、M03-NUM-001 | 真实与随机向量；signed/unsigned、非零 zero-point、极值、长 K、bias、tail mask、round tie | 精确整数输出相同；位宽证明覆盖合法范围；仅启用已支持模式；近似误差按 TBD-08 |
| T-COMPUTE-02 / RTL+Impl | M08-TM-001、M08-ERR-001、M07-TM-001 | 随机 stall/reset；综合与实现；时钟/CDC/资源报告 | stall 不破坏状态；reset 不出旧结果；实现后时序和预算按冻结 TBD-06，未冻结不签核 |
| T-INTEG-01 / RTL+Board | M00-TM-002、M00-TM-003、M00-ERR-001、M05-TM-002、M06-TM-002、M07-TM-002 | S2MM/MM2S/PL 完成不同顺序；末 beat stall；中间 work 故障；随后重启 | 单方完成不发布结果；所有 work 完整才成功；恢复后首任务正确 |
| T-E2E-01 / PC+Board | M03-FR-002、M04-FR-002、M04-ERR-001、M00-IF-007 | 固定标准语料与 MIC 回放；三模式对比 logits/state/text/CER | 无未解释差异；精度阈值预先冻结；输入/前处理/decoder 配置一致 |
| T-E2E-02 / Board | M04-TM-001、M04-TM-002、M04-TM-003、M05-ERR-002、M00-IF-004 | 长时间采集+推理、启停、设备异常、资源紧张；统计队列/内存/错误 | 无泄漏/死锁/越界；异常有界恢复或离线；稳态连续性满足冻结负载 |
| T-PERF-01 / Board | BENCH-001～006 | 按 PERFORMANCE_BENCHMARK 固定输入/模式/线程/时钟；测 CPU 与全 PL 路径 | 原始数据可复现；结果与阈值分开；收益只能由同口径配对实测支持 |
| T-CONTRACT-01 / Review+Model+RTL | M00-TM-006、M00-IF-014、M00-TM-007、M00-IF-015、M00-TM-008、M00-IF-016、M00-FR-006 | 依规范生成请求/响应、同拍 reset/error/cancel/done、epoch/期限事件序列；跨 M5/M6/M7/M8 比对 | 所有参与方使用相同边沿/优先级/身份；内部同步取消与外部 AXIS 保持规则不混淆；未知参数不被猜定 |
| T-AUDIO-04 / RTL+Board | M01-TM-004、M01-TM-005、M01-TM-006、M01-TM-007、M01-ERR-002 | 半 slot 启动、LRCK 早晚边界、P=1/末 beat stall、FIFO 满、BCLK 停止快照、stop/overflow 与 period 完成竞争 | 样本位序/提交边沿正确；不重发末样本，不伪造短包 TLAST；旧 epoch 不进入新流 |
| T-PRE-03 / Host+ARM | M02-TM-002、M02-TM-003、M02-TM-004、M02-TM-005、M02-FR-002 | period 重复/缺失、部分 push 后满、RESET 与 EOF、消费者持块时清队列、拷贝失败、重启 ACK | 每 lease 归还一次；RESET 不被满队列阻塞；EOF 有序且 flush 一次；旧在途对象不被强制释放 |
| T-MODEL-03 / PC | M03-FR-003、M03-NUM-002、M03-IF-006、M03-IF-007、M03-TM-001 | schema 负例、非整 Tile/多 K 分片、按字节 pack/unpack、动态参数变化、准备中断及改 hash | 0..work_count-1 顺序/输出覆盖完整；输入段对齐/长度正确；半成品不发布；原/改图独立状态轨迹 |
| T-RUNTIME-03 / Host+ARM | M04-TM-004、M04-TM-005、M04-TM-006、M04-TM-007、M04-FR-003 | 假后端安排 RESET 在 submit 前/WAIT 中/完成未发布时；重复 EOF、等待期限到、unpack 失败、无设备 CPU Ref | 旧 generation 文本不发布；Compute 不返回半输出；资源清理和 ACK 顺序正确；模式不静默改变 |
| T-DMA-04 / Mock+Board | M05-TM-005、M05-TM-006、M05-TM-007、M05-TM-008、M05-TM-009、M05-FR-003 | 三完成事件全排列/重复；callback 早于 issue 返回；取消/期限/最后组装竞争；编程中进入恢复；音频回调乱序 | 唯一终态；WAIT_EXPIRED 不放 Buffer；terminate 后不再 issue；旧事件只引用旧对象；OFFLINE 保留隔离 |
| T-CTRL-03 / RTL | M06-TM-003、M06-TM-004、M06-ERR-003、M06-TM-005、M06-TM-006、M06-TM-007 | AW/W 独立到达、B/R stall、同拍读写、HI/LO 快照、busy START+完成、ABORT+response、busy ERROR IRQ | write_commit 单一生效；读旧值；故障立即可见而终态待 quiescent；冲突裁决与计数周期精确 |
| T-DATA-03 / RTL | M07-IF-002、M07-TM-003、M07-TM-004、M07-TM-005、M07-TM-006、M07-FR-003 | 变 BRAM 延迟、A/B 读返回不同步、pending MAC stall、末 result 与 slice_rsp 顺序、末 AXIS beat+cancel | 配对向量无错位；不提前复用 bank；仅有效输出 row-major；取消不撤回 stalled 外部 beat |
| T-COMPUTE-03 / Reference+RTL | M08-TM-002、M08-NUM-006、M08-NUM-007、M08-TM-003、M08-TM-004、M08-FR-001 | 跟踪 accepted/committed；长 K、多片、最后乘积延迟、片间等待、result stall、参数变化、cancel 同拍 | 每个有效输出每个真实 K 恰累加一次；后处理一次；无旧状态；response 不先于最终结果消费 |

## 4. 重点断言与故障注入

RTL 必须检查 AXIS stall 稳定、TKEEP/TLAST 合法、bank 不双写、合法地址范围、first_k/last_k 次序、busy 配置不变、完成只发生一次、reset 清 valid。CDC 检查覆盖 I²S FIFO、计数快照、IRQ/复位释放。是否采用 SVA/formal 及工具由后续验证实现确定，不把计划当已有覆盖率。

驱动测试需覆盖重复/失效 handle、offset+length 溢出、allocation generation 复用、映射存活时 close、取消与 IRQ 竞争、DMA 错后残余写、provider reset 同时影响双通道。使用可控故障注入，不以随机稳定运行代替错误路径覆盖。

对部分无法在板上安全复现的异常，使用仿真/驱动 mock 并记录证据层级；不能宣称该板级用例已通过。

## 5. 进入与退出门槛

| Gate | 对应原里程碑 | 进入条件 | 退出证据 |
|---|---|---|---|
| G0 可行性 | M0 | 既有总体架构 | T-MODEL-01/02/03、ARM32 最小 Custom Op 和原模型可运行；关闭关键 TBD-01/02 |
| G1 音频 / CPU 基线 | M1/M2 | 固定模型前处理、板卡资料 | T-AUDIO、T-PRE、CPU_ONLY 正确性和初步资源/RTF；MIC 路由确认 |
| G2 DMA 合同 | M3 | 冻结 device/IP/内存策略和接口草案 | T-DMA 全套、基础 M6 控制验证、loopback 与恢复；关闭 TBD-04/05/07 中相关项 |
| G3 单算子 | M4 | 真实子图、数值合同和本地参数冻结 | T-CTRL/T-DATA/T-COMPUTE/T-INTEG；板上输出与 Golden；资源/时序报告 |
| G4 混合模型 | M5 | G0～G3 及匹配部署包 | T-E2E-01/02；状态/精度、长期内存与恢复通过 |
| G5 性能结论 | M6 | 正确性通过且指标定义冻结 | T-PERF-01、配对完整报告；有收益才称优化有效 |

音频与 CPU 软件可在依赖满足后独立推进；真实 M7/M8 格式冻结不得跳过 G0。G4 通过不自动代表满足实时性能。整体设计文档完成不等于任何 Gate 已通过。

## 6. 覆盖、缺陷与复测

每个 requirement ID 至少关联一个测试；以本表为初始追踪矩阵，新增接口要求同时补测试。协议 corner、错误类别、shape/dtype/量化组合应列功能覆盖清单，覆盖目标 TBD-08；不能用代码覆盖率替代功能正确性。

失败保留输入、seed、trace、原始计数和版本。修复后复测受影响用例以及其依赖链：量化/改图变更必须重跑模型+compute+E2E；DMA/ABI 变更必须重跑 DMA+control+integration+runtime；纯文档链接调整仅需文档检查。

无实际执行结果时，报告中填写 NOT_RUN，不填零错误率、100% 覆盖率或假定性能值。

## 7. v0.2 行为验收要求

当前共 32 项计划用例；新增九项是时序/逻辑验收，不能只用旧测试的最终输出比对替代。所有这些实现测试仍为 NOT_RUN。规范修订/静态检查不等于 RTL、ARM32 或板测 PASS。

每个事件轨迹至少记录 `domain, edge_or_monotonic_sequence, pre_state, input_event, fire/commit, post_state, tag/epoch, counters, expected_effect`。RTL scoreboard 使用采样前状态和握手推进；软件测试以状态锁/队列操作的线性化顺序建立 oracle，不使用墙钟 sleep 决定谁先发生。

| 必测竞争 | 明确期望 |
|---|---|
| 最后输出 VALID=1、READY=0 | 输出与计数保持，不报 DONE；soft ABORT 不撤回外部 beat |
| 最后 response 与 ABORT commit 同拍 | 已发生握手可消费但结果作废，不发布正常 DONE |
| fault + cancel + done 同拍 | fault 优先，首错稳定，安全停机后错误终态 |
| 前一 job 终态后旧 callback 到达 | 不改变已发布终态，不置新 job 完成位 |
| WAIT_EXPIRED 后立即释放 slice | 拒绝/延迟释放；在途所有权仍属于 job |
| 最后 work 完成、output 组装尚未完 | job 仍未成功；取消可以获胜 |
| 采集队列满且消费者正在处理旧块 | 清队列不 free 消费者所有块；RESET 可唤醒 worker，ACK 后才新 epoch |
| EOF 与 RESET 同时可见 | RESET 优先，不 flush/发布旧流正常 final |
| 最后 K 输入已接收但乘积尚未提交 | 无 slice_rsp，保持累加上下文 |

给定不同合法参数，必须覆盖最小、非整 Tile、多 K 分片、尾部 partial beat、不同 BRAM 延迟与随机 stall；合成参数用于协议/公式验证，要与真实模型向量结果明确区分。完整接口/行为审查记录见 [SPEC_REVIEW](SPEC_REVIEW.md)。

## 8. 子模块验收追踪（v0.3）

以下将 53 个实现单元逐一关联到原有 32 项测试，扩展其内部用例，不把已有编号重置或把文档检查当作执行。每项必须同时满足其实现文档 F 指标、相关行为 requirement 和所用 profile 的 D/M 条件。真实模型/ARM32/板测子项缺失时不得以 synthetic 结果替代。

| 实现单元 / 详细判据 | 关联测试 | 当前结果 |
|---|---|---|
| [M1.S01](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-01/02 | ADC 探测配置的 I²C 写与短样本板测 PASS，生产 profile 和采样率实测待验 |
| [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-01/04 | 合成板测的选声道与符号扩展 PASS |
| [M1.S03](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-01/03 | 合成板测的 XPM FIFO 跨域传样 PASS |
| [M1.S04](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-01/03 | 合成板测的 PCM32、TKEEP 与 TLAST PASS |
| [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-03/04 | 合成板测的启动与复位后重新采集 PASS |
| [M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md) | T-AUDIO-02/03/04 | 合成板测的源计数与零掉样快照 PASS。Linux 只读归档通过 Ubuntu 真内核合成验证。PS 快照解码通过冻结计数、错误注入和时钟边界测试。真实 MIC 的快照与录音待验。[Linux 归档](../../reports/P2-004/20261125-mic-ps-linux-archive/summary.md) · [证据解码](../../reports/P2-004/20261125-mic-ps-facts/summary.md) |
| [M2.S01](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-02 | NOT_RUN |
| [M2.S02](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-01 | NOT_RUN |
| [M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-01 | 领航者 ARM32 上通过合成输入的跨 period 重采样、数值参考、EOF 和 RESET 子项。实际 MIC 回放待验。[ARM32 前处理](../../reports/P2-004/20261124-arm32-preprocessing/summary.md) |
| [M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-02 | NOT_RUN |
| [M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-03 | NOT_RUN |
| [M2.S06](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md) | T-PRE-01 | NOT_RUN |
| [M3.S01](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-MODEL-01 | PASS，固定发行包/文件来源子项。[验收](../../reports/P1-001/20261118-model-source/summary.md) |
| [M3.S02](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-MODEL-01 | PC 原图、状态与代表量化节点子项见[裁判验收](../../reports/P1-002/20261120-m3-referee/summary.md)，ARM32 / 部署相关证据待完成 |
| [M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-COMPUTE-01、T-MODEL-02 | 双投影位宽证明及 CPU 整数等价通过。[P1-005 双投影](../../reports/P1-005/20261123-dual-projection/summary.md) |
| [M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-E2E-01、T-MODEL-02 | 两段音频的双投影改图逐 chunk 状态、logits 与文本等价通过，板上端到端待验。[P1-005 双投影](../../reports/P1-005/20261123-dual-projection/summary.md) |
| [M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-MODEL-03 | 8×8 双投影的 Tile、K、段表、copy plan 与声明容量通过离线校验，部署 ROM 待验。[参考工作表](../../reports/P1-006/20261123-navigator-8x8-reference/summary.md) |
| [M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-DATA-01、T-MODEL-03 | 192 个真实包的独立字节/INT64 检查和合成尾 Tile 通过，板端数据流待验。[独立 oracle](../../reports/P1-006/20261123-navigator-8x8-reference/raw/oracle/result.json) |
| [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md) | T-MODEL-01/03 | `REFERENCE_READY` 离线发布、文件身份和篡改负例通过，硬件部署待验。[参考包](../../reports/P1-006/20261123-navigator-8x8-reference/summary.md) |
| [M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01) | T-RUNTIME-01、T-MODEL-02 | Windows PS 子项通过。覆盖清单信任锚、模型/工作表/库损坏、启动前拒绝和两种离线模式的真实转写。ARM32 原生启动校验及 HYBRID 组合待验。[P5-002 离线启动](../../reports/P5-002/20261125-offline-startup/summary.md) |
| [M4.S02](../spec/implementation/04_ASR_RUNTIME_IMPL.md) | T-RUNTIME-01/02/03 | Windows 与领航者 ARM32 的最小注册和实际会话子项 PASS。真实 sherpa 单流固定投影的完整语音转写与 RESET 后恢复通过离线子项。[P1-003](P1_003_RUNTIME_SMOKE.md) · [固定投影 Decode](../../reports/P6-001/20261125-m4-sherpa-fixed-decode/summary.md) |
| [M4.S03](../spec/implementation/04_ASR_RUNTIME_IMPL.md) | T-E2E-02、T-PRE-03 | NOT_RUN |
| [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-RUNTIME-02/03 | ARM32 CPU_ONLY 两档流回放已通过。文件输入 worker 的 EOF、队列和 RESET 通过主机及 QEMU 回归，真实 sherpa 转写通过 Windows 验证。受控后端验证了 RunContext 唤醒及清理后 ACK。真实 MIC 和 PL 控制待验。[P1-004 板测](../../reports/P1-004/20261122-navigator-b1/summary.md) · [文件输入验收](../../reports/P6-001/20261125-m4-file-inference-worker/summary.md) · [RunContext 离线验收](../../reports/P6-001/20261125-m4-run-context-cancel/summary.md) |
| [M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-01/02/03 | 最小 Custom Op 的 Windows 与 ARM32 板端输出和调用序列 PASS。固定投影与显式 PS 后端通过 Windows 和 QEMU Cortex-A9 的 ORT 双节点、数值及故障回归。Worker 到 ORT 的取消和解绑顺序通过离线验证，Windows 完整图的三个语音 chunk 逐位匹配。真实 DMA 与部署算子待测。[P1-003](P1_003_RUNTIME_SMOKE.md) · [P5-001a](../../reports/P5-001/20261125-fixed-projection-ort-host/summary.md) · [ORT Run 绑定](../../reports/P6-001/20261125-m4-ort-run-binding/summary.md) |
| [M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md) | T-E2E-01/02、T-RUNTIME-02 | PS 离线管道覆盖非整块及非样本对齐写入、单 final 和异常输入。领航者通过 CPU_ONLY 有限实录，也通过实麦采集与 PL HYBRID 并行的有限闭环。HYBRID 在录音期间发布 14 条非空中间结果，完整排空后发布唯一 final，与同录音的 CPU_ONLY 回放一致。持续负载、反复启停和故障恢复归 P6-003。[流式推理验收](../../reports/P6-001/20261125-m4-stdin-streaming/summary.md) · [实麦 HYBRID 板测](../../reports/P6-002/20261125-navigator-mic-hybrid/summary.md) |
| [M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md) | T-RUNTIME-02 | NOT_RUN |
| [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-ARCH-01、T-DMA-01 | Simple provider 板上绑定、armed、实际长度与 stop 读回通过。独立 HP1 S2MM SG provider 的绑定、描述符、实际 IRQ 和停止通过。[DMA 回环](../../reports/P3-004/20261124-navigator-dma-loopback/summary.md) · [Audio SG 实板验收](../../reports/P3-005/20261124-navigator-audio-sg/summary.md) |
| [M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-DMA-01 | staging ABI、固定表测试和实板提交/丢弃通过。执行 ioctl 待验。[固定提交](../../reports/P3-002/20261124-target-staging/summary.md) |
| [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-DMA-02 | staging 的 coherent 分配、VMA 引用及账本实板通过。执行中的关闭竞态、压力与容量待验。[固定提交](../../reports/P3-002/20261124-target-staging/summary.md) |
| [M5.S04](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-DMA-02、T-RUNTIME-03 | 双投影打包与拷贝计划通过。Linux HAL 显式提交及错误清理通过替身测试，板上与 Custom Op 接入待验。[固定提交证据](../../reports/P3-002/20261124-fixed-submit/summary.md) |
| [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-DMA-01、T-INTEG-01 | 合成联合探针和真实投影诊断均通过 RX armed→M6 START→MM2S。板测专用执行器通过冻结和动态输入的整投影数值检查、用户态 HAL 输出拼装及 ORT 流式提交。固定 PCM 的每次投影均具三方完成和物理 IRQ 证据。通用 staging 执行及完整故障恢复覆盖待验。[整投影联合板测](../../reports/P6-002/20261125-hybrid-enablement/summary.md) · [HYBRID 配对板测](../../reports/P6-002/20261125-navigator-hybrid-ab/summary.md) |
| [M5.S06](../spec/implementation/M5_P3_004_ASYNC_EVENTS.md) | T-DMA-04 | 宿主与 ARM32 通过事件全排列和期限边沿。异步实板通过真实 RX armed close、START 后取消、真实回调的迟投递和最终引用归零。[归约验收](../../reports/P3-004/20261124-m5-async-events/summary.md) · [异步实板](../../reports/P3-004/20261124-navigator-m6-async/summary.md) |
| [M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md) | T-DMA-04、T-INTEG-01 | 受控恢复 gate 板测通过独立 OFFLINE、未停写时保留引用、放行后真实停机及迟证明。真实 provider 永久阻塞和外部解绑待验。[异步实板](../../reports/P3-004/20261124-navigator-m6-async/summary.md) |
| [M5.S08](../spec/implementation/M5_P3_005_AUDIO_SG_PERIOD.md) | T-AUDIO-02/04、T-DMA-03/04 | 宿主及 ARM32 覆盖乱序、归还、失效和停止证明。SG 实板覆盖合成块、跨 epoch 租约与安全回收；P6-003 有限实麦的约 2 秒读取暂停期间，HP1 与 M5 仍各有完成事件，恢复读取后消费全部 224 个 period。六轮启停的全局 CMA 探针门槛超限。正式 P2-004 快照、短 TLAST、长期连续采集和描述符耗尽仍待验。[核心验收](../../reports/P3-005/20261124-audio-period-core/summary.md) · [P6-003 板测](../../reports/P6-003/20261125-navigator-stability/summary.md) |
| [M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-01 | 合成 AXI-Lite 边沿、响应背压与地址子项通过。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) |
| [M6.S02](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-01 | 合成寄存器访问、配置快照和复位子项通过。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) |
| [M6.S03](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-01 | 合成固定 work 的 ID、输入输出长度及非法配置子项通过。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) |
| [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-02 | 合成完成/取消/错误仲裁通过，缺失 TX 的 ABORT 与复位上板通过。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) · [联合板测](../../reports/P3-004/20261124-navigator-m6-joint/summary.md) |
| [M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-02 | 合成 IRQ 状态、使能、首错和 W1C 子项通过。联合探针独立收到 DONE IRQ。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) · [联合板测](../../reports/P3-004/20261124-navigator-m6-joint/summary.md) |
| [M6.S06](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md) | T-CTRL-01 | 合成字节计数、周期计数和保留边沿子项通过。[M6 结果](../../reports/P3-003/20261124-m6-control-synthetic/summary.md) |
| [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md) | T-DATA-01 | 分片调度和末片提交门控通过代表性仿真，实际输出握手后发布成功响应。[联合验收](../../reports/P4-004/20261125-navigator-projection-core/summary.md) |
| [M7.S02](../spec/implementation/M7_8X8_PROJECTION_FEED.md) | T-DATA-01/02 | 8×8 双投影代表包、TKEEP/TLAST 和 PARAM 异常通过。[输入子项](../../reports/P4-003/20261123-m7-feed-8x8/summary.md) |
| [M7.S03](../spec/implementation/M7_8X8_PROJECTION_FEED.md) | T-DATA-01/03 | A/B bank 地址、每拍装载及同步读取有联合仿真与独立综合证据。[输入子项](../../reports/P4-003/20261123-m7-feed-8x8/summary.md) |
| [M7.S04](../spec/implementation/M7_8X8_PROJECTION_FEED.md) | T-DATA-01/03 | 首组向量时序、连续供数、背压、向量与 M8 结果通过代表性仿真。[输入子项](../../reports/P4-003/20261123-m7-feed-8x8/summary.md) |
| [M7.S05](../spec/implementation/M7_8X8_RESULT_TX.md) | T-DATA-01 | 独立回归覆盖顺序、tag、坐标、last、接收和提交边沿。[输出验收](../../reports/P4-003/20261125-m7-result-tx/summary.md) |
| [M7.S06](../spec/implementation/M7_8X8_RESULT_TX.md) | T-DATA-01 | 奇偶末拍、TKEEP/TLAST、无效字节、背压和取消通过。两条真实 work 与 Golden 逐字匹配。[输出验收](../../reports/P4-003/20261125-m7-result-tx/summary.md) |
| [M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-DATA-02 | 验证错包锁故障、已呈现拍排空、ABORT 同拍抑制新拍和协调复位。系统 DMA 停机证据待验。[联合验收](../../reports/P4-004/20261125-navigator-projection-core/summary.md) |
| [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-01/03 | 合成阵列的分片上下文与参数拒绝 PASS，部署 profile 待测 |
| [M8.S02](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-01/03 | 合成阵列的操作数、标量零点及类型扩展 PASS |
| [M8.S03](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-02/03 | 合成阵列的错拍、提交延迟与多个 K 在途 PASS |
| [M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-01/03 | 合成阵列以及两处真实投影的长 K 整数仿真通过，部署 profile 待验。[双投影 RTL 回放](../../reports/P1-005/20261123-dual-projection/summary.md) |
| [M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-01/03 | 合成阵列的完整 K 累加值输出 PASS，部署后处理待定 |
| [M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md) | T-COMPUTE-02/03 | 合成阵列的结果排序、背压、响应与取消 PASS |

M1 的合成 I²S 和 ES8388 ADC 两种来源均已在实板通过短样本的 PL 接收和 AXIS 自检。M8 合成阵列子项由 Icarus 与 XSim 各复跑 13 个配置，并完成 4×4 独立综合和实板自检。[M1 合成板测](../../reports/P2-002/20261121-audio-board/summary.md) · [M1 实板 ADC](../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md) · [M8 仿真和综合](../../reports/P4-002/20261121-systolic-icarus-synth/summary.md) · [M8 板测](../../reports/P4-002/20261121-systolic-board/summary.md)

### 8.1 必须加入的子模块边界场景

- T-CONTRACT-01/T-MODEL-03：profile 必填/位宽/count 溢出负例、同源常量身份、全 job staging 容量不满足的拒绝；部署包不能含 TBD。
- T-PRE-01/03：PCM 正满量程的 float32 舍入、短 push 无输出、借用输入生命周期、有序 EOF 与独立 RESET、池容量按 samples 限制。
- T-DMA-02/04：不可变 kernel 描述副本、token 返回失败、组装期间取消、executor/recovery 不互等、close/remove 和无法停机隔离。
- T-CTRL-03：AW/W 分离、无 stall 3周期写间隔/2周期读间隔、VALIDATE 实际 ROM latency、busy ERROR 与 W1C 的边沿。
- T-DATA-01/03：byte parser 跨 beat 元素、同步 RAM 请求/响应、pending write 未完成、串行 A/B 向量配对与实际 RAM latency。
- T-COMPUTE-01/03：P_LANES 不整除物理输出数、有效 M/N mask、每组 bank address、最后 q committed 前不响应、group 精确周期与 generation 取消。

### 8.2 覆盖与退出

每个 S ID 至少交付正常、边界、相关错误/取消场景的事件证据和自身指标表；没有外部环境上界的 stall 测试验证保持与可隔离，不伪造固定完成时间。生成/检查公式采用独立枚举 oracle，不能只调用被测 packer 后再调用其 inverse。

本轮新增的是设计与追踪关系。所有 32 项实现测试与 53 个实现单元的真实验收保持 NOT_RUN；文档链接/表格/公式的检查结果单列在 SPEC_REVIEW。

## 9. 可执行测试合同：步骤、Golden 与退出条件

本节补齐现有32项测试的执行依据，不创建假PASS脚本。每个环境/子场景独立记录；缺模型/板卡/profile时相应子项BLOCKED，其他子项可单独执行。完整canonical Requirement→Implementation→Test见[追踪表](REQUIREMENTS_TRACEABILITY.md)。第3节输入边界与本节共同适用。

通用流程：校验输入/profile/hash及阈值 → 初始化干净epoch/stream → 按下面步骤驱动 → 逐事件比较独立oracle → 执行关闭/恢复并核查引用 → 保存原始trace/退出码。同步竞争用barrier/可控虚拟时钟，不用sleep概率猜测。RTL随机stall有seed和单次最大stall上界；无限stall单列安全保持/取消用例，不能期待正常done。

| Test ID / 分层 | 测试输入与操作顺序 | Golden / 预期输出 | Pass-Fail与证据 |
|---|---|---|---|
| T-ARCH-01 / Review+Board | 读取BOM/原理图/实际板身份及BD/DT；逐项比对GP/HP/IRQ/reset与owner | 用户架构与已验证板级文档；一DMA控制主体、域对应表 | 不匹配FAIL；尚未读取实物/资料为BLOCKED，保存来源和revision |
| T-CONTRACT-01 / Review+Host+RTL Integration | 由同一schema生成两端类型；核对全部公共字段/位宽、audio request/ACK、PARAM快照、正常rsp/fault；改变版本、缺字段、reset边沿与非法枚举 | 公共合同的字段表、pre/post规则与独立协议模型；Fixed/Proposed/TBD来源表 | 两端编码/范围一致，非法项无副作用；未知生产参数拒绝；取消不混同外部AXIS撤回；保留各层trace而非以Review替代RTL |
| T-MODEL-01 / Host+ARM trace | 固定模型/外部权重；检查graph/type/opset；驱动首/中/尾chunk并导出shape/state | 原始ONNX及独立原模型运行；有序I/O与state记录 | 无缺失来源/未解释shape；错误arith轴、NaN scale、越界zp拒绝；未知真实模型不能PASS |
| T-MODEL-02 / Host | 同一音频给独立原图与CUSTOM_REF；每chunk比较，再比较重排向量 | 原模型logits/state；独立宽整数或已冻结浮点参考 | 整数完全一致，浮点/CER按预设容差；不得互喂state或只比最终文本 |
| T-MODEL-03 / Host Unit | 有限shape/work/segment；枚举tail/非连续view；改offset/hash/axis/容量或中断发布 | 独立坐标/字节oracle与schema；输出每元素一次、K完整 | 合法pack完全一致；缺profile/TBD/错误mode不发布生产包，DMA次数0；保留negative-case日志 |
| T-AUDIO-01 / RTL | I²S BFM按profile产生左右不同/极值/非整启动；异相时钟、有限AXIS stall | BFM的所选channel W位序列、source_index及P样本packet | 每有效样本恰一次、符号/位序/keep/last一致；时序trace可定位首错 |
| T-AUDIO-02 / Board | 固定MIC/增益/时钟，录制已知输入和静音，在声明负载下持续采集 | 独立时钟测量、输入参考、WAV sample数和metadata | 时长/质量/采样率按TBD-03/08/09预冻结；正常负载零未解释丢样 |
| T-AUDIO-03 / RTL+Board | I²C失败/停BCLK/耗尽FIFO/半period STOP/reset，然后重启 | 错误FSM、原始事件计数和新epoch首样本 | 故障可观测，无短包伪完整，无旧epoch消费；无时钟不伪报snapshot成功 |
| T-AUDIO-04 / RTL+Board | P=1、LRCK早晚边界、末beat停顿、计数临界值；晚snapshot与取消竞争 | pre/post协议oracle、request_id/epoch账本 | 无末样本重复、无回绕/撕裂快照；旧响应不得解锁新START；CDC结构另检，仿真不能证明亚稳态概率 |
| T-PRE-01 / Host+ARM Unit | 同一PCM整段和随机切块；满量程/脉冲/扫频/零输入/EOF | 固定重采样算法独立参考及同配置feature dump | 输出计数相同，数值/频响按预设容差；无输入不产生DATA；f32正端舍入按合同 |
| T-PRE-02 / Host+ARM Unit | lease mock与真实period；消费延迟、重复/缺失sequence、队列满/close | 引用/所有权模型，sample连续区间 | 归还一次、无悬空指针、容量不超限、旧epoch不能进入新流 |
| T-PRE-03 / Host+ARM Unit | barrier控制push/pop/RESET/EOF；枚举旧ACK、停写、stream READY顺序；copy失败 | tagged AudioEvent状态机和lease计数 | EOF总数一致；RESET不受满队列阻塞；仅在旧流退出+停写+新READY后START |
| T-RUNTIME-01 / ARM Integration | 实际sherpa session执行最小CustomOp；三模式启动；错hash/ABI/shape | 注册计数与输出参考、已冻结构建矩阵 | CustomOp真实调用有证据；CPU两模式无设备open；错误在DMA前拒绝 |
| T-RUNTIME-02 / ARM Unit+Integration | 非空/空音频、多chunk、两线程配置、重复EOF/reset和建销 | CPU_ONLY状态/文本和生命周期账本 | 空流Decode=0、空final恰一次；单owner；无内存残留/死锁，阈值未冻结不作性能PASS |
| T-RUNTIME-03 / Host+ARM Unit | mock在ORT工作线程Compute；SUBMIT前/WAIT中/完成后取消；抛异常/迟返回/WAIT_EXPIRED | RunContext refs、generation、输出发布状态机 | 旧结果发布0；无异常穿越ABI；context借用清零后才销毁；无半输出或错误模式回退 |
| T-DMA-01 / RTL+Board Integration | loopback各长度、对齐/上限/零长；依次RX arm、START、TX | 输入byte pattern及三方事件/有效长度 | 逐byte一致、无越界；单事件不完成；armed能力须真实provider证据 |
| T-DMA-02 / Driver+Board | ownership角色切换、跨owner/错误generation、长度溢出、fd close与mmap refs | TX/RX/aggregate lease模型及kernel copy oracle | kernel只在RX完成后读；用户只在SUCCESS后读aggregate；no UAF/double-free，release不授予在途复用 |
| T-DMA-03 / Board | 音频SG暂停消费/描述符耗尽，与加速DMA并发，再重启 | period顺序、slot状态及源计数 | 不覆盖CPU_OWNED；错误epoch显式失效；稳定负载/时长按冻结配置 |
| T-DMA-04 / Mock+Board | 完成排列/重复/旧回调；无callback推进虚拟deadline；组装中超期；provider停止不返回 | token/状态/lease/timer/refs模型，单一终态 | 超期独立唤醒；copy结束前不复用RX；OFFLINE监督不被阻塞且保持pin；板层另证明停写 |
| T-CTRL-01 / RTL | AW/W先后/同时、R/B stall、WSTRB、地址边界、busy写、LO/HI读 | 独立寄存器模型和AR pre快照 | 仅commit写一次、读旧值、stall稳定、权限/保留位正确 |
| T-CTRL-02 / RTL | done/error/abort/reset与IRQ mask/W1C组合 | 事件优先级与sticky模型 | 首错保持、error忙时可见、set胜clear、无旧done |
| T-CTRL-03 / RTL+Driver mock | 逐边沿驱动非法高地址、RO零strobe、busy RW零strobe、快速START失败/完成 | 公共AXIL优先级、active_tag与status见证、所选profile时序 | 无alias/误fault；无写接受见证不启动正常TX；周期只与已选择reference profile比较 |
| T-DATA-01 / RTL | M8 stub与元素索引pattern；跨beat元素、PARAM、padding、多slice/tail | 独立坐标→packet oracle、每个元素访问计数 | 包/向量/输出完全一致，K和输出覆盖恰一次，未读旧PARAM |
| T-DATA-02 / RTL | 短/长包、keep孔洞/零keep、早/缺TLAST；末输出stall时abort/reset | 事务fire/计数、fault和停止模型 | 非法包不成功；pending外部beat保持；reset后首work无旧数据 |
| T-DATA-03 / RTL | 参数化RAM延迟；最后result写延迟，slice_rsp提前valid；参数改变/取消 | received/committed ledger、独立bank/ready oracle | 最终rsp.ready等全部write commit；result.ready不环等；TX无早读，参数快照不变 |
| T-COMPUTE-01 / Host Ref+RTL | 真实与synthetic矩阵；mixed signedness/zp/axis、极值、长K、bias/tie | 按真实ArithmeticRecord的独立宽整数/显式overflow参考 | 精确输出差异0；未支持mode拒绝；近似容差先冻结，不能以名称INT8简化 |
| T-COMPUTE-02 / RTL+Impl | 随机有限stall/reset；不同合法参数；运行综合/实现约束 | 协议稳定性断言、资源账本和实现后时序报告 | 无未知状态/未约束CDC；资源/时序在冻结预算内；无报告为BLOCKED |
| T-COMPUTE-03 / RTL | 多K片、最后MAC延后commit、P不整除物理输出、result stall、片间参数改变 | accepted/committed与每acc更新次数、row-major结果及slice_rsp | accepted不冒充完成，bias一次，最后result前无rsp；cancel排空旧generation |
| T-INTEG-01 / RTL+Board | TX/RX/M6完成任意排列；RX先arm；START见证；最后copy中取消再首任务 | 单job全work组合状态机及byte Golden | 任一未满足不SUCCESS；恢复后首任务正确；仅本地reset不授予DDR复用 |
| T-E2E-01 / Host+Board | 同语料/前处理/decoder分别跑三模式，含MIC回放与reset | 原始CPU模型logits/state/text和固定CER统计 | 整数/浮点阈值分开，CER按同一预声明规则；未解释差异FAIL |
| T-E2E-02 / Board | 冻结负载下长流/频繁启停、输入故障、CPU/内存压力 | epoch/结果/内存与恢复状态账本 | 无越界/死锁/泄漏；故障恢复或OFFLINE且保留引用；连续性和时长阈值预设 |
| T-PERF-01 / Board | 同输入/构建/时钟/线程配对B1/B2/B3，交错重复并采原始区间 | 性能文档口径与预冻结目标，不把CPU时间当数值Golden | 数据可重算/区间不重复；收益/实时目标分别达成才PASS该项；未测填TBD |

### 9.1 本次关键回归场景标识

报告在现有test ID下加scenario后缀，至少包含 `ownership_rx_to_kernel`、`deadline_without_irq`、`timeout_during_assembly`、`blocked_recovery_provider`、`final_result_write_pending`、`empty_eof`、`customop_worker_context`、`restart_before_stream_ready`、`zero_strobe_busy`、`start_readback_witness`、`param_snapshot_identity`。这些是可复现场景标签，不是已执行结果。

T-RUNTIME-03另在control投递与结果实际入队之间设置barrier，验证两种线性化顺序；T-DMA-04在RX armed等待时取消，验证recovery能获得配置guard；T-COMPUTE-03同时覆盖合法尾片k0/kv变化和非法全局K跳变，不能把所有extent变化都作为错误。

### 9.2 签核层级

Review通过只说明合同和追踪一致；Host Unit通过只说明该环境的算法/状态；RTL通过不证明板级DMA一致性；综合满足不证明完整模型精度/收益。生产签核需固定模型/ABI/profile和对应ARM/Board证据。结果状态保持NOT_RUN，所有TBD由实际证据关闭。

## 10. M9 应用服务测试扩展（2026-11-26）

[M9 Specification §13](../spec/09_PS_APPLICATION_SERVICE.md) 定义T-APP-01～15的输入、执行步骤、独立oracle、故障点和通过条件，是本组测试的权威执行合同。它们均为NOT_RUN，不包含在旧版32项测试的历史统计中；host、ARM32和真实MIC/网络结果分别记录。

| Test ID | 覆盖范围 |
|---|---|
| T-APP-01 | wire schema、UTF-8、64位字段、长度与版本负例 |
| T-APP-02 | 单会话、命令幂等、并发start与旧epoch |
| T-APP-03 | partial替换、唯一结果消费、EOF与JSONL |
| T-APP-04 | 健康音频截止、有限窗口stop、abort与资源证据 |
| T-APP-05 | M4发布/取消、final/cleanup和超期竞态 |
| T-APP-06 | 事务crash、UNKNOWN提交、恢复与资源隔离 |
| T-APP-07 | 全局补传、ACK丢失、游标/回收与跨会话发现 |
| T-APP-08 | primary fencing、observer隔离与背压 |
| T-APP-09 | 容量/序号预留、存储错误、长度和队列边界 |
| T-APP-10 | 外部持久接收、去重、总结outbox与UI独立性 |
| T-APP-11 | ARM32部署、实例锁、升级/恢复与init |
| T-APP-12 | 真实有限MIC→网络→PC落盘/总结stub |
| T-APP-13 | 配对性能、长稳、资源和断网窗口 |
| T-APP-14 | 角色/allowlist/配置和迁移负例 |
| T-APP-15 | 受影响M4与既有CPU_ONLY接口回归 |

需求映射见[追踪表](REQUIREMENTS_TRACEABILITY.md)。APP-G0～3见M9 §13.1；不能将HTTP响应、进程退出或socket send成功当作录音完整、DMA停写或对端持久确认。已有Issue #1～4及原G0～G5验收门槛保持原状态。

## 11. 当前串口原型验收（2026-11-27）

[串口规格 §8](../spec/09A_PS_SERIAL_PROTOTYPE.md#8-最小验收与独立判据) 为 T-SER-01～06 的权威步骤和独立判据，全部 NOT_RUN。阶段 A 被动控制台演示可先交付；阶段 B 要有实际 UART 独占/日志隔离证据。前节 T-APP/APP Gate 属于后续网口方案，延期保留，不作为串口前置。

| Test | 检查范围 |
|---|---|
| T-SER-01 | 现有 JSONL、人工终端/接收切换、文本比对与人工确认 |
| T-SER-02 | UTF-8 分片、超时半行、多帧、边界、坏包与恢复 |
| T-SER-03 | 三命令、单会话、响应关联、旧实例与重连 |
| T-SER-04 | 有限窗口停止、终态顺序、资源证据与慢串口 |
| T-SER-05 | 异步总结、重复/空 final、存储与 UI 故障 |
| T-SER-06 | 实板独占串口、回退、有限实麦、拔线与安全重复。CPU_ONLY 预热须核对预热期间无录音、首轮与后续轮的 DMA 启动和首块延迟、同一识别器下的独立 stream，以及各轮 PCM 对冷加载参考的定稿一致性。 |

已有 G0～G5 和 T-APP 不因串口演示自动通过。USB 拔线不等于停止录音；完整 final、资源回收、PC 接收和模型总结分别判定。

## 12. 中文 TTS、播放与切换验收（2026-11-27）

本节汇总 20 项执行合同。对应规格维护详细输入、独立 oracle、故障时序和失败条件。[逐项追踪](REQUIREMENTS_TRACEABILITY.md)绑定需求、实施单元及任务。[PS 复跑指南](TTS_PS_RUNTIME.md#已执行验收)链接已经执行的子项与结果。

| Test | 权威执行合同 | 验证范围 |
|---|---|---|
| T-TTS-01 | [M10 §7](../spec/10_TTS_RUNTIME.md#7-故障恢复和验收) | 来源、资产身份、负例与初始化清理 |
| T-TTS-02 | 同上 | UTF-8、长度/token、中文前端与读音 |
| T-TTS-03 | 同上 | PC 合成、格式/声音、PCM 所有权 |
| T-TTS-04 | 同上 | ARM32 ABI、单/双线程、性能与互斥 |
| T-TTS-05 | 同上 | 生命周期、Run 内取消、发布/退出竞态 |
| T-TTS-06 | 同上 | 全局请求/片段容量、PCM峰值与背压 |
| T-PLAY-01 | [M11 §8](../spec/11_AUDIO_PLAYBACK.md#8-验证合同) | 重采样、舍入、PCM/声道/边界 |
| T-PLAY-02 | 同上 | 独立 I²S monitor、FIFO/CDC、末帧 |
| T-PLAY-03 | 同上 | TX DMA/lease、停止/回调/隔离 |
| T-PLAY-04 | 同上 | 真实 DAC/输出口、固定 WAV 与时钟 |
| T-PLAY-05 | 同上 | EOF/cancel/排空、段级ACK、恢复 |
| T-PLAY-06 | 同上 | 计划静音、真实欠载、压力与内存 |
| T-SWITCH-01 | [M9B §9](../spec/09B_SPEECH_MODE_CONTROL.md#9-验收执行合同) | 初始化/Run互斥、常驻/单驻留、无资源分支 |
| T-SWITCH-02 | 同上 | 有限 ASR 收尾、final 与资源安全分离 |
| T-SWITCH-03 | 同上 | 取消/发布/迟到代次与唯一终态 |
| T-SWITCH-04 | 同上 | 模型/播放 proof、guard、停钟/恢复 |
| T-SWITCH-05 | 同上 | wire v2、长度/容量/版本/实例、控制优先 |
| T-SWITCH-06 | 同上 | 真 ASR→TTS→ASR 及锁定输入回归 |
| T-SWITCH-07 | 同上 | 重复切换、内存、冷热与完整性能 |
| T-SWITCH-08 | 同上 | 断线、超期、关机、故障与安全保留 |

TTS-G0～G4 的必需证据见 [P9 计划 §5](../TTS_DEVELOPMENT_PLAN.md#5-gate-与完成定义)。Host/mock/PTY、RTL、ARM32、真实数字输出、模拟播放和实麦切换分别填写状态；Board 缺失不妨碍完成有依赖证据的 host 子项，但不能签核对应真实 Gate。所有性能/稳定阈值在运行前记录，未达到如实 FAIL 或目标未达，不事后改判据。

P9-T04 的领航者固定 WAV 资格验证已通过。报告记录 TX DMA、I²S 逐位仿真、实板声学回录、自然排空、取消和重播，以及尚待运行的外部仪器和压力子项。[P9-T04 实测报告](../../reports/P9-T04/20261128-navigator-playback/summary.md)
