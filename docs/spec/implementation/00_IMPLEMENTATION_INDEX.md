# 子模块实现合同与指标入口

> v0.2 · 2026-11-15 · 实现设计，尚未编码/仿真/板测。本文与八份子模块文档细化 v0.2 行为合同；参数、工具版本与真实性能没有因此冻结。

导航：[公共接口](../00_INTERFACE_CONTRACT.md) · [开发计划](../../AGENT_DEVELOPMENT_PLAN.md) · [测试计划](../../verification/TEST_PLAN.md) · [性能口径](../../verification/PERFORMANCE_BENCHMARK.md) · [ADR / TBD](../../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 使用方法与约束优先级

先读公共接口，再读模块行为规格，最后按本文链接领取子模块。行为规格定义可观察结果；实现文档选择内部结构和交付边界。实现不得以“内部优化”改变握手、数学、所有权、异常恢复或身份语义。冲突先修订相关规格和 ADR。

子模块 ID `Mx.Syy` 是实现/验收单元，不是新的功能模块、进程或线程。表中的源码路径是**未来交付位置**，不表示源码已实现。对应父目录已按[项目结构与开发位置](../../PROJECT_STRUCTURE.md)建立，逐文件归属和测试目录从该入口查询；目录中只保留必要说明/占位。源文件可以包含紧密相关的辅助类型，但不得把不同所有者的状态混放到全局对象。既有 P 任务保留，子模块作为其可分别验收的工作项。

| 模块 | 子模块数 | 实现文档 | 主任务 |
|---|---|---|---|
| M1 | 6 | [采集与 CDC](01_AUDIO_CAPTURE_IMPL.md) | P2-001/002，P2-004 集成 |
| M2 | 6 | [前处理与队列](02_AUDIO_PREPROCESSING_IMPL.md) | P2-003 |
| M3 | 7 | [模型、Reference 与离线编译](03_MODEL_PREPARATION_IMPL.md) | P1-001/002/005/006 |
| M4 | 7 | [运行时与 Custom Op](04_ASR_RUNTIME_IMPL.md) · [固定投影离线后端](M4_P5_001_FIXED_PROJECTION_BACKEND.md) · [固定投影 ORT Run 绑定](M4_FIXED_ORT_RUN_BINDING.md) | P1-003/004，P5，P6 |
| M5 | 8 | [驱动、HAL 与 DMA](05_SHARED_MEMORY_DMA_IMPL.md) · [提交与 Buffer 主机参考](M5_P3_002_SUBMIT_MOCK.md) · [Linux staging](M5_P3_002_LINUX_STAGING.md) · [固定投影 HAL](M5_P3_002_HAL_STAGING.md) · [固定提交](M5_P3_002_FIXED_SUBMIT.md) | P3-001/002/004/005/006，P5-001 |
| M6 | 6 | [寄存器与工作控制](06_ACCELERATOR_CONTROL_IMPL.md) | P3-003，P4-004 |
| M7 | 7 | [包处理、存储与供数](07_DATAFLOW_BUFFER_IMPL.md) · [U4 A/B 双复用离线组接口](M7_U4_AB_GROUP_V1.md) | P4-001/003/004 |
| M8 | 6 | [折叠计算与结果提交](08_COMPUTE_ENGINE_IMPL.md) | P4-001/002 |
| M9（当前串口原型） | 依任务交付，不新增 S 编号 | [串口原型](../09A_PS_SERIAL_PROTOTYPE.md)，§7 归属、§8 验收 | P8-S01～S04 |
| M9（后续网口规划） | 8 | [PS 应用服务与外部接口](../09_PS_APPLICATION_SERVICE.md)，§3 实现单元、§14 任务包 | P8-001～008（延期） |

既有 M1–M8 合计 **53 个子模块**，新增 M9 的 **8 个计划单元**另计；M9 实现/测试均未执行。公共代码 `ps/include/`、`pl/rtl/common/` 与 `scripts/model_preparation/` 由集成任务登记唯一维护方；不为同一 ABI 维护多份手抄常量。

## 2. Proposed 参考实现基线

1. M1 用真实音频串行时钟接收、异步 FIFO 跨到音频 AXIS 域；控制快照采用握手。M6/M7/M8 使用同一计算时钟域，外部 GP 的跨域放在边界 IP。
2. PS 用有界对象池和 mutex/condition-variable 队列开始实现。Audio Worker 与 Inference Worker 两个生产线程边界保持不变；内核回调仅记录事件，耗时动作交给 executor/recovery。
3. M5 初版在 submit 前准备本 job 的全部不可变输入 packets；内核顺序执行 work、复用一个接收 Tile 区并将结果组装到私有完整输出。内存必须先通过容量门槛，不能假定 1 GB 足够。此选择以简化取消、生命周期和首版交接为目的，不承诺最优带宽。
4. M7 使用单套 A/B 存储、一个有效结果 Tile，接收、装载、计算和输出分阶段。8×8 候选在同一单缓冲约束下通过 A 行 bank 和 B 宽字并行供数。[8×8 供数合同](M7_8X8_PROJECTION_FEED.md)
5. M8 采用**输出方向折叠、K 顺序执行**的参数化计算：一次锁存一组 A/B 向量，`P_LANES` 个乘加通道依次更新各输出组，完成该 q 的全部输出后才接收下一个 q。不在首版引入脉动阵列或多个向量在途。

这些是本轮实现选择，见 ADR-020～022。`P_LANES`、Tile 尺寸、RAM 延迟、频率和数值类型仍须由真实模型与实现报告决定。保守串行结构用于先建立可测基线；性能不达标必须按完整路径证据优化，不能修改指标来掩盖。

## 3. 参数的唯一来源与生成方向

未来 `model/metadata/implementation_profile.json` 为一次构建的联合输入，采用已验证 schema；它不是允许应用随时修改的配置。真实部署不接受缺失/TBD 项。协议仿真允许独立 `synthetic` profile，报告必须标注 `deployable=false`。

| 参数组 | 字段与单位 | 所有者 / 冻结证据 |
|---|---|---|
| 音频 | `Fs_capture, Fs_model` Hz；`W` bits；slot/sample edge/channel；`P` samples；FIFO/ring/queue 容量 | M1/M2/M5；TBD-01/03/05 |
| 模型 | 输入输出与 state、有限 shape、`M,N,K`、算术步骤、量化 axis、输出 dtype | M3；TBD-01 |
| 计算 | `MT,NT,KT,P_LANES,W_A,W_B,W_ACC,W_Y,R_RAM,R_ACC,R_RESULT,L_MUL,L_ADD,L_VALIDATE`；容量单位显式 | M6/M7/M8；TBD-06，位宽证明及资源报告 |
| 传输 | `B_AXIS` bytes/beat、最大传输 bytes、alignment、DMA mask、DRE、RX armed 证明方法 | M5；TBD-04 |
| 身份 | schema/layout/arith/UAPI 版本、block/shape/work 表、构建 ID、全量 hash | M3/M5/M6；TBD-07 |
| 验收 | float 容差、输入清单、deadline、队列余量、负载、时长、RTF/延迟目标 | 验证/系统负责人；TBD-08/09 |

生成链：M3 规范化表 → schema/容量检查 → `ps/include/asr_contract_generated.h`、`pl/rtl/common/asr_contract_pkg.sv`、测试配置和 work ROM → 同一 manifest 绑定 hash。RTL package 定义 packed channel 类型；软件生成头定义显式序列化字段。二者**不是**靠相同内存布局互转。

生成器至少定义下列类型及静态断言，避免每个叶子自行选择位宽：

| 类型 / 字段 | 宽度规则 / 边界 |
|---|---|
| `tag_t` | HOST_TAG 对应32位；software epoch/job_seq 不截断为 tag 代替 |
| `slice_id_t` | 能表示该 build 最大合法 slice_id，至少1位；溢出检查用扩展计数 |
| `m_count_t,n_count_t,k_count_t` | 分别能表示0..MT、0..NT、0..KT，含上界；0 只用于计数，不是合法有效 extent |
| `row_t,col_t,q_t` | 能表示0..MT-1、0..NT-1、0..KT-1，至少1位；比较先扩展到 count 类型 |
| `operand_vec_t` | M7 传原编码 A/B，宽度 MT*W_A 与 NT*W_B；M8 中心化位宽另由区间证明派生 |
| `result_value_t` | W_Y bits，输出类型/endian 来自 arith/layout；不是任意 C++ int |
| `byte_count_t` | 匹配 M6 字节计数寄存器及 DMA/packet 上限；不能自然 wrap |
| `error_t,config_id_t,block_id_t,shape_id_t,work_id_t` | 对齐寄存器和生成表；数值编码 TBD-07，reserved 值明确拒绝 |

每个请求 payload 在 fire 锁存；同步 pulse 型辅助接口必须写明发生边沿和唯一接收者，不能将 pulse 当作可背压 valid。外部 AXIS/AXI-Lite 与公共 valid/ready 通道均使用 IF-X 的规则。

参数检查至少包括：所有维度/深度为正；`P_LANES <= MT*NT`；axis 字节宽度合法；所有 count/offset 乘加使用可检测溢出的宽整数；RAM/FIFO 容量满足最大合法 work；未知算术模式拒绝；address index 类型宽度采用 `max(1,ceil(log2(depth)))`，count 类型能表示 depth 本身。具体 register/UAPI 编码继续由 TBD-07 冻结。

首版 packet 的原始元素 W_A/W_B/W_Y 必须为8的正整数倍且属于已批准 dtype，`sizeof(element)=W/8`；不支持隐式4位打包。内部中心化/累加位宽不受该字节对齐限制。R_RAM、R_ACC、R_RESULT 的具体包装延迟分别记录，不能用一个“BRAM=1拍”替代所有接口；L_VALIDATE 与最终后处理的步骤 latency 也必须随 profile 进入周期 oracle。

## 4. RTL 端口、复位和事件标准

所有以下逻辑通道沿用 [M00-TM-006、M00-IF-014、M00-TM-007、M00-IF-015、M00-TM-008、M00-IF-016、M00-FR-006](../00_INTERFACE_CONTRACT.md)；端口名是实现命名合同，最终位宽从 profile/package 生成。

| 通道 | 数据方向 / payload | 接收者责任 |
|---|---|---|
| `work_req` / `work_rsp` | M6→M7 的工作描述 / M7→M6 的成功响应及计数 | 一个 work 在途；响应不能代替 DMA 完成 |
| `tile_req` / `slice_rsp` | M7→M8 的 tag、slice、有效 extent、arith_cfg_id/param_snapshot/work_origin / M8→M7 的成功响应 | 一片在途；非末片保留累加上下文 |
| `mac` | M7→M8；tag、slice、q、`A[MT]`、`B[NT]` | 一次 fire 是一个完整逻辑外积；内部可折叠多个周期 |
| `result` | M8→M7；tag、row、col、value、last | row-major，仅有效 M/N，stall 稳定 |
| `fault` | M8→M7→M6；sticky valid + 首错身份/原因 | 立即传播，无须等待正常 response |
| `cancel_req` / `quiescent` | M6→M7→M8 / 反向 | 同步内部取消；外部 AXIS pending beat 保持 |

每个 RTL 子模块端口额外包含其所属 `clk_*`、`rst_*` 和必要的 `reset_done`；AXIS/AXI-Lite 信号方向按 master/slave 明确。顶层仅连线/参数传递；功能控制放在明确的子模块。复位异步断言、各接收域同步释放的实现须匹配 FPGA/IP，复位首个非复位边沿不接受事务。RAM payload 不整阵列复位，清 valid/指针并在使用前覆盖/初始化；模型权重 ROM 初始化不随软取消丢失。

跨域多位数据用 FIFO 或保持到 ACK 的快照总线；不得逐位同步 PCM/counter 后拼回。控制请求必须保持到确认，不能假定两个触发器能捕获任意窄脉冲。最终 CDC/RDC/时钟约束列表由板级集成签核，静态协议说明不能替代检查报告。

## 5. 指标分级与报告格式

| 类别 | 含义 | 示例及判定 |
|---|---|---|
| F：功能硬约束 | 现在就可以精确定义；实际结果仍 NOT_RUN | 双完成=0；非法访问=0；整数逐元素差异=0；未归还 period 覆盖=0 |
| D：可推导指标 | 由已冻结参数、状态和握手推导 | 存储 bits、MAC 次数、每包 beats、确定性空载周期；保留公式和适用条件 |
| M：测量门槛 | 需要真实负载/器件/工具证据 | 时钟、LUT/BRAM/DSP、RTF、p99、最大稳定负载；目标值/测量值分别 TBD |

“0 错误”是验收要求，不是已测结果。对于无限背压或 BCLK 停止，不给虚假的有限正常完成时限；验收分别证明 stall 稳定、可取消/隔离以及明确环境约束下的完成上界。

每个子模块报告使用：`submodule_id, parent_task, requirement_ids, test_ids, profile_hash, environment, inputs_hash, expected, observed, status, evidence_paths, open_tbd`。性能逐项保存 `metric, unit, scope, formula_or_target, measured, sample_count, method`。所有当前 `observed/measured` 为空或 TBD，`status=NOT_RUN`。

## 6. 实施顺序

先做 schema/类型/纯参考和可控 mock；再做叶子模块与单元事件轨迹；然后按模块集成；最后接真实 IP/ARM32/板卡。共享 interface package、profile、工作表生成和 test oracle 先于消费者，测试 oracle 不从 RTL 的内部实现抄写。

每个子模块达到“可交接”需交付：真实源码/配置、构建入口、一个正常路径和相关边界/故障用例、版本化接口、原始日志与指标表。目录/空类/总是 PASS 的脚本不算完成。子模块完成不自动改变所属 P 任务、G Gate 或硬件部署状态。

## 7. 审查后的规范层级

公共合同是跨模块唯一权威；父规格负责功能与验收；本目录保存可选用的 Proposed 参考实现和对应周期/容量模型。Fixed/Proposed/TBD 与编译时/运行时可变性是两个独立维度，定义见公共合同。参考实现文件名不构成已创建源码，生产配置须有冻结证据。

原 `M1-001`、`IF-X01` 等编号保留为历史兼容别名；规范性编号使用 M01-FR/IF/TM/NUM/ERR 形式，逐项映射见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)。叶子 S ID 保留，不新增另一套模块。没有冻结数值模型时，只可证明参数化接口原型，不能宣称真实模型可独立落地。

## 8. 中文 TTS 增量实施入口（2026-11-27）

原 M1～M8 的 53 个单元不重编号。新增 [M10 TTS](../10_TTS_RUNTIME.md) 定义 M10.S01～S05，[M11 播放](../11_AUDIO_PLAYBACK.md) 定义 M11.S01～S06，[M9 模式](../09B_SPEECH_MODE_CONTROL.md) 定义 M9.V01～V04；细化卡直接在这些父规格中维护，避免复制一套不同合同。[P9 开发计划](../../TTS_DEVELOPMENT_PLAN.md) 给出任务依赖、可写路径、证据及 TTS-G0～G4。

P9-T03 的[领航者固定 WAV 资格接口](M11_P9_T03_NAVIGATOR_TX.md)绑定播放格式、寄存器/UAPI、provider 和 reset/停止证明，供 P9-T04 实现与独立验证使用。此实例的部署属性为 `deployable=false`。
