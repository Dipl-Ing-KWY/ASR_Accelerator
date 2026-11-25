# Specification Review Report

> v0.2 · 2026-11-15 · 文档审查与精修已完成；下表为修改前形成的 Gap Analysis。当前结论：协议/参数化开发 RISKY（需采用同一 Proposed Contract/profile）；真实模型与生产部署 BLOCKED（证据未取得）。

导航：[公共合同](../spec/00_INTERFACE_CONTRACT.md) · [原审查历史](SPEC_REVIEW.md) · [测试计划](TEST_PLAN.md) · [ADR](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 范围与判定方法

检查现有总体设计、开发计划、公共合同、M1～M8 行为与实现规格、测试/性能文档和 ADR。保留八模块、53 个子模块及固定子图/ARM32/DMA 架构，在原文件修订；不编写 RTL/C++。P0 表示可能产生错误结果、死锁或内存生命周期错误；P1 表示可导致独立实现不兼容或不可验收；P2 表示追踪/维护缺口。这是缺陷优先级，不是开发计划的 P0 阶段。

## 2. 修改前 Gap Analysis

| Gap | 级别 | 原位置与问题 | 影响 / 修订方向 | 状态 |
|---|---|---|---|---|
| GAP-01 | P0 | M5-105 将全部目标定义为设备独占写；实现 S05 却由 CPU 组装完整输出 | 区分 TX packet、RX Tile、CPU aggregate 三种 lease；消除非法 CPU 读取和错误复用 | 文档已修订，见第4节 |
| GAP-02 | P0 | M5-101 仍提 HAL executor，M5 实现把 executor 放内核；submit 接受后的 packet 填写也可误解为二次修改 | 明确唯一内核执行权、提交前 immutable packets 和受管理元数据 | 文档已修订，见第4节 |
| GAP-03 | P0 | deadline 有数值定义，未完整定义无回调时由谁唤醒、组装结束时 work deadline、恢复 worker 阻塞 | 独立 timer/事件裁决，终态和回收证据分离 | 文档已修订，见第4节 |
| GAP-04 | P0 | M6/M7/M8 概述仍含 done/error 合一响应；公共合同正常 rsp 与 fault 已分离 | 清除旧接口别名/错误字段，fault 不等待正常完成 | 文档已修订，见第4节 |
| GAP-05 | P0 | M7 WAIT_SLICE.ready 恒1 与结果 pending write 全提交才 TX 的实现条件不充分一致 | 末片响应接纳以实际结果写提交为条件，result 通道继续独立接收 | 文档已修订，见第4节 |
| GAP-06 | P1 | WaveBlock 布尔 end/discontinuity 与 DATA/EOF/RESET 事件类型并存；字段名硬编码16k | 统一带类型音频事件、索引单位、EOF/RESET ACK 和资源生命周期 | 文档已修订，见第4节 |
| GAP-07 | P1 | Tensor strides、PARAM/runtime metadata、M1 控制与快照只有部分逻辑字段 | 在公共合同定义完整语义类型/API/端口，未冻结 wire ABI 显式 Proposed/TBD | 文档已修订，见第4节 |
| GAP-08 | P1 | AXI-Lite 零 WSTRB 与 busy/权限检查顺序存在分支；PS 如何确认 START 接受未定义 | 明确判定优先级和 ACTIVE_TAG/STATUS 读回见证，不假设 writel 返回 BRESP | 文档已修订，见第4节 |
| GAP-09 | P1 | M7 参数区过早只读、旧资源公式未显式计入 M8 独立结果 RAM；prefetch/同域仍有可选旧描述 | 对齐存储阶段、资源账本、当前协议域和 Proposed 内部优化 | 文档已修订，见第4节 |
| GAP-10 | P1 | 候选模型、完整 job staging、折叠引擎等有“固定/必须”表述，缺统一配置状态 | Fixed/Proposed/TBD 分离；固定架构不等于参数/性能已验证 | 文档已修订，见第4节 |
| GAP-11 | P1 | 独立 Agent 缺 canonical requirement 类型、直接 Requirement→子模块→Test 追踪 | 规范编号并保留旧别名，新增追踪矩阵和模板 | 文档已修订，见第4节 |
| GAP-12 | P1 | 测试多为场景列表，Golden、过程、停止/退出与测试层级未统一展开 | 给已有测试补可执行步骤、oracle、通过/失败与环境门槛 | 文档已修订，见第4节 |
| GAP-13 | P2 | 各模块章节组织不同、实现细节另有来源但入口未显示十项质量覆盖 | 保留合理章节，增加统一导航/配置表和签核边界，不复制正文 | 文档已修订，见第4节 |
| GAP-14 | P0 | Inference Worker 唯一拥有 stream，未明确 ORT 可在内部 worker 执行 Custom Op；空输入 EOF 未在 READY 状态闭合 | 区分 stream owner 与 Compute 调用线程，绑定 run context；定义零样本终止 | 文档已修订，见第4节 |
| GAP-15 | P1 | 精确数值合同有原则，但动态参数的轴/合法域与算术身份、请求到实际参数快照的映射仍可分歧 | 增加数值签核记录、运行期参数校验和参数存储到计算快照的端口合同 | 文档已修订，见第4节 |

## 3. 未闭合证据与就绪边界

当前没有真实 ONNX 分析、ARM32 运行、provider 验证、RTL 仿真或板测结果。逻辑协议可以按所选 Proposed profile 开发 mock/参数化原型；真实模型数值/位宽、生产 ABI、引脚/时钟、容量、资源和性能签核仍受 TBD-01～10 阻塞。后续把“文档问题已修订”与“该硬件已验证”分开记录。

## 4. 已完成修订与跨模块闭合

| 范围 / Gap | 修订结果与权威位置 | 验证入口 |
|---|---|---|
| M1↔M2，经M5；06/07 | [公共合同](../spec/00_INTERFACE_CONTRACT.md)统一PcmPeriod、tagged AudioEvent、model-rate索引、AudioControl/快照与取消；[M1](../spec/01_AUDIO_CAPTURE.md)/[M2](../spec/02_AUDIO_PREPROCESSING.md)处理丢样、旧响应与EOF总数 | T-AUDIO-04、T-PRE-01/03、T-CONTRACT-01 |
| M2↔M4；06/14 | [M4](../spec/04_ASR_RUNTIME.md)明确唯一stream owner与ORT工作线程RunContext，空EOF直接空final；旧ACK/停写及新READY之后才START | T-RUNTIME-02/03、T-PRE-03 |
| M3↔M4；07/15 | [M3](../spec/03_MODEL_PREPARATION.md)规定ArithmeticRecord及来源/axis/动态参数合法域；dense Tensor与materialize规则由公共合同统一 | T-MODEL-01/03、T-COMPUTE-01 |
| M4↔M5；01/02/03 | [M5](../spec/05_SHARED_MEMORY_DMA.md)区分TX/RX/CPU aggregate、内核executor与HAL pack、release与close、旧epoch合法lease归还；独立timer和OFFLINE监督不提前解pin | T-DMA-02/04、T-RUNTIME-03 |
| M5↔M6；04/08 | [M6](../spec/06_ACCELERATOR_CONTROL.md)统一work_req/rsp/fault，零strobe检查优先级，START以active tag/status见证；不假设CPU写返回BRESP | T-CTRL-03、T-INTEG-01 |
| M6↔M7；04/05/09 | 成功rsp与fault分离；[M7](../spec/07_DATAFLOW_BUFFER.md)在最终结果写提交后才接末片rsp；公共计算域固定于本版合同 | T-DATA-03、T-CTRL-03 |
| M7↔M8；05/09/15 | [M8](../spec/08_COMPUTE_ENGINE.md)接受显式param_snapshot/work_origin、锁定首片动态参数；有效结果/累加/数值模式按ArithmeticRecord | T-DATA-01/03、T-COMPUTE-01/03 |
| 配置/结构/追踪；10/11/12/13 | 每份父规格补十项阅读入口与配置状态表；已有实现细节保留为Proposed参考；[模板](../spec/SPEC_TEMPLATE.md)、[171条追踪](REQUIREMENTS_TRACEABILITY.md)、[32项执行合同](TEST_PLAN.md)补齐 | 文档检查及T-CONTRACT-01，实际实现测试仍NOT_RUN |

修订后的可观察语义要求只有一个权威来源；两份参考代码可以内部不同，但须绑定同一合同/profile、生成类型和算术记录。旧141个需求ID保留兼容别名；原147条行为/性能要求仍在，本轮补充24条形成171条，覆盖原53个子模块和32项测试。规范正文只定义一次，追踪表不复制另一份需求内容。

## 5. 剩余 TBD 与下一步取证

- **TBD-01/02**：P1取得固定模型与external weights，导出实际graph/shape/state/quant和ArithmeticRecord；在ARM32实际sherpa session执行最小Custom Op及原/改图。完成前不冻结M8真实数值或宣称模型支持。
- **TBD-03/04/07**：P2/P3核匹配板revision的原理图/Codec/XDC与BSP/provider；证明RX armed、停止/回调同步/reset范围，再生成同源CSR/UAPI/schema/package并跑互通负例。逻辑API完整不等于物理ABI已经存在。
- **TBD-05/06**：P1-006/P3-002核完整job输入staging与系统内存；P4核Tile/参数快照宽度/BRAM bank/累加范围、综合和实现时序。完整job packets及串行供数/折叠参考可能需要因容量/性能调整，未承诺装得下或达到实时。
- **TBD-08/09/10**：先登记语料、容差、负载/时长/期限与资源/性能目标，再按TEST_PLAN与Benchmark测量；功耗只有适用且有测量协议时纳入。未知门槛不以零值或推导上界代替。

允许继续：统一schema草案、参数化协议/状态mock、独立数学与布局参考。禁止签核：缺少真实模型、ARM32、provider或实现后时序证据的生产包。原P任务/Gate保持待执行，已修订Gap不是实验关闭证据。

## 6. 验证范围与交付清单

文档检查覆盖结构/链接及显式锚点、canonical ID唯一性与旧别名一一对应、Requirement→Implementation→Test全覆盖、32项测试执行合同、33个任务无环依赖、各模块配置状态入口、历史原文hash及非文档文件未改。静态事件模型仅核对规格的组合条件，不是驱动/RTL执行结果。

最终复核还明确：只有executor取得本work的一次性assembly claim才允许copy/组装发布；部分完成事件与重复回调不得进入该分支。发布与RESET共享线性化域；等待armed不持恢复所需guard；合法尾片k0/kv变化与错误配置变化分开验证。对应补充归入GAP-02/03/14/15及原测试编号。

文档检查结果：27份Markdown中171条规范定义唯一，141个旧别名一一映射，171行追踪覆盖53个子模块和32项测试；32项测试均有输入/步骤/Golden/Pass-Fail执行合同；33个P任务依赖无环。1,037处内部链接及其中644处显式锚点校验通过；根目录历史总体设计hash不变，docs总体设计仍完整保留历史原文前缀。未执行任何模型/RTL/ARM32/板级测试。

直接更新现有公共合同、八模块及原九份实现文档，并同步开发计划/测试/性能/ADR。仅新增用户要求的三份正式文档：SPEC_TEMPLATE、REQUIREMENTS_TRACEABILITY、本报告；SPEC_REVIEW保留之前审查历史并转向本报告，不并行维护第二套现状。未创建RTL/C++代码、模型、bitstream或Git提交。
