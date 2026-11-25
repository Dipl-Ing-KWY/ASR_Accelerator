# Module Specification Template

> v0.1 · 2026-11-15 · 用于新增模块；保留现有模块的合理章节，通过阅读入口覆盖十项质量要求即可，不要求机械重排旧文档。

导航：[公共合同](00_INTERFACE_CONTRACT.md) · [需求追踪](../verification/REQUIREMENTS_TRACEABILITY.md) · [测试计划](../verification/TEST_PLAN.md) · [审查报告](../verification/SPEC_REVIEW_REPORT.md)

## 1. Overview & Scope

填写模块名称/唯一职责、上下文、输入变为输出的目标、Non-goals。明确哪个模块拥有每项共享资源；写明是否依赖真实模型/板级配置。版本头必须区分 Draft/Proposed/Frozen 和 NOT_RUN/已验证范围。

## 2. Dependencies & Architecture

列上游/下游及公共合同的准确ID，模块内部子单元、职责、状态/存储所有者、未来代码路径和交付顺序。需要框图时表示控制/数据/时钟方向，不用一条模糊箭头代替请求/响应/故障通道。依赖写到具体P任务/产物hash，不能只写“等待软件”。

## 3. Interface Specification

| Name | Direction / Owner | Type / Width / Unit | Legal values / Valid condition | Accept / Response / Error |
|---|---|---|---|---|
| 待填写 | 唯一生产者/消费者 | 显式位宽/布局/单位 | 范围、前置、版本 | 线性化点、背压、失败是否有副作用 |

RTL列完整clock/reset/valid/ready/payload/IRQ；地址是byte还是word、相对还是系统地址必须明确。寄存器另列offset、访问权限、reset值、reserved/WSTRB、busy条件、读副作用、W1C。软件列调用上下文、并发、输入借用/所有权、返回值、异常、取消及生命周期。结构与编码未冻结时写Proposed Contract和生成/冻结前置，不手抄不一致ABI。

Tensor列dtype/rank/dims/byte stride/layout/endian/quant；packet列段offset/payload/span/padding/TLAST/TKEEP；logical byte与physical allocation分别记。公共类型只链接引用，不再定义相同名称的变体。

## 4. Functional Requirements

格式为 `Mxx-FR-nnn`、`Mxx-IF-nnn`、`Mxx-TM-nnn`、`Mxx-NUM-nnn`、`Mxx-ERR-nnn`。每条只在一个权威文件定义；至少写清触发条件、允许输入、可观察效果、禁止副作用及验收oracle。

示例占位（不是本项目已登记需求）：`Mxx-TM-nnn：当valid且非ready时，生产者保持payload/valid；只有共同域reset或公共合同允许的同步内部cancel可撤销；检查每个stall边沿。`

不要用“尽可能快”“适当处理”等作唯一标准。需要多个子场景的需求可分解验收条目，但不得把需求ID重复定义为不同含义。保留兼容别名时同时更新唯一映射表。

## 5. Timing & Concurrency

| Pre-state | Input / Guard / Priority | Post-state / Outputs | Ownership / Counter effect |
|---|---|---|---|
| 待填写 | pre值判断，明确同拍事件优先级 | valid产生/保持/撤销条件 | 恰一次副作用及未知事件的处理 |

给正常路径、stall、reset/cancel/error、恢复后第一笔事务的轨迹。延迟写明从哪个接受边沿到哪个结果可用/握手边沿；可变延迟给界限前提。无限背压不宣称有限完成。软件定义锁顺序、等待不持哪些锁、callback/worker/owner、deadline独立触发源和退出/引用回收。

## 6. Memory & Dataflow

列每个buffer/bank：容量公式、布局、读写口/延迟、所有者状态转换、复用条件、对齐、是否可cache、内存屏障和设备地址域。pin/ref只代表存活，lease代表访问权。DMA完成、本地完成、输出组装与向消费者发布必须分别定义。权重是否跨work复用、尾部是否参与计算须写明。

## 7. Configuration & Parameters

| Parameter | Status | Value / Unit / Scope | Source / Owner | Prerequisite / Evidence | Impact |
|---|---|---|---|---|---|
| 待填写 | Fixed / Proposed / TBD | 编译/部署固定或何种空闲状态可改 | 用户约束/实际模型/文档/实测 | P任务、hash、日志或测试 | 上下游与回归范围 |

Fixed是已确认要求，不是实现PASS；Proposed是候选/选定参考，未证明数据不能转Fixed；TBD无默认生产值。状态、可变性和验证状态三者分开。未知量注明具体获得方法与阻塞范围，合成profile必须non-deployable。

## 8. Performance & Resource Constraints

分别列F功能硬判据、D符号推导、M待实测门槛。每项包含单位、起止事件、适用工作负载、测量方式、目标依据、实测值与前置门槛。统计分位需给N及方法；不能把理想MAC/AXIS上界当实测吞吐。CPU/RSS/DMA映射去重，RAM/BRAM碎片与重复结果存储计入，clock给实现后约束报告。

## 9. Verification & Acceptance

| Test / Scenario | Requirement | Level / Prerequisite | Input / Steps | Golden / Expected | Pass-Fail / Evidence |
|---|---|---|---|---|---|
| 待填写 | canonical ID | Review、Host/ARM Unit、RTL、Integration、Board分别记录 | 可控事件/输入seed/参数及操作顺序 | 独立oracle、精确输出或预冻结容差 | 失败条件、日志、profile/hash、NOT_RUN初态 |

至少覆盖正常、最小/最大合法边界、非法输入、stall/重入、取消/超时、reset后首事务；与该模块无关的项写N/A及理由。测试程序尚未编写时明确“执行合同”，不伪造命令或结果。每项关键需求至少有一个具体测试，追踪同时指向实施单元。

## 10. Open Issues & Risks

列TBD ID、未知项、失效后果、负责模块/前置任务、取证步骤、允许先做/禁止签核的输出。结论按层级给READY/RISKY/BLOCKED；协议原型可开展不等于真实部署可签核。修改跨模块语义同步公共合同、ADR、追踪与测试，记录原因和兼容性影响。
