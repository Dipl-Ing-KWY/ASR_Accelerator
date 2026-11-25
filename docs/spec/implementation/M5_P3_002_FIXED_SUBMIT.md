# P3-002 内核固定投影提交与不可变 TX 快照

2026-11-24 · M5.S02/S03/S04 · Proposed staging ABI v1 · `offline_reference` · `deployable=false`

[公共接口合同](../00_INTERFACE_CONTRACT.md) · [M5 父规格](../05_SHARED_MEMORY_DMA.md) · [子模块实现](05_SHARED_MEMORY_DMA_IMPL.md) · [Linux staging](M5_P3_002_LINUX_STAGING.md) · [HAL 准备合同](M5_P3_002_HAL_STAGING.md) · [UAPI](../../../ps/include/asr_uapi.h)

## 1. 适用范围与接受含义

本增量在已有 QUERY、ALLOC、TX mmap 和 RELEASE 之上增加 `SUBMIT_FIXED` 与 `DISCARD_FIXED`。用户选定一个编译进驱动的固定投影，并交接同一打开文件下的 TX、RX Tile、CPU aggregate 原始 allocation。驱动核验身份与容量，pin 三份对象，保留一份用户不可写的 coherent TX 快照，返回当前 staged job 的不透明 token。

`SUBMIT_FIXED` 成功只表示 staging 已被内核接受和保留。它没有 DMA descriptor、DMA issue、M6 MMIO、work 执行、输出组装、wait/cancel 或结果交付；RX 和 aggregate 继续对用户私有。该 token 不包含 device epoch，不是父规格运行任务的 `epoch + job token`，也不启动 job/work deadline。`DISCARD_FIXED` 只销毁这份未执行的 staging；不能用作后续运行任务的 `cancel_and_drain`。

父规格的唯一内核 executor、RX armed、三方完成、deadline 与恢复合同继续适用于 P3-004 的执行路径。后续加入实际执行前须补齐该路径的状态、epoch、期限、输出发布和停止证明，不能把本合同的 staging 接受直接解释为运行 submit。

| 内容 | 状态与依据 |
|---|---|
| 双投影 shape、work 顺序、包段与输出覆盖 | Fixed 于选定 P1-006 参考包；包仍为 `REFERENCE_READY`、`deployable=false` |
| 固定提交结构、token、pin、快照与回滚 | 本文 Proposed 合同，消费同一 UAPI v1；不冻结生产 ABI |
| 真实 coherent/CMA 可用容量、VMA 并发和设备生命周期 | 需目标内核与板上证据；交叉构建和主机替身测试不能代替 |
| 真实执行、部署身份、provider armed/stop 与性能 | 后续 P3-004/006、P5 验收；本轮不关闭相关 TBD |

## 2. 固定表的唯一来源

输入为 [P1-006 manifest](../../../model/prepared/20261123-navigator-8x8-reference/manifest.json)、其引用的 [profile](../../../configs/model_preparation/navigator_dma_8x8_reference.json) 及两份 canonical schedule。[同一生成器](../../../scripts/model_preparation/generate_hal_projection_tables.py) 先调用 M3 `validate_bundle`，核验 manifest、来源、文件哈希、schedule 和容量，再分别生成 HAL 表与内核 C 表。生成失败须终止构建，不能使用手写表、用户表或未验证缓存替代。构建证据记录 manifest/profile/schedule/生成器/生成表的来源与 SHA-256。

内核编译表保存投影 ID、32 字节 schedule SHA-256、精确 TX/RX/aggregate 逻辑长度，以及每个 work 的 TX slot offset、packet 长度、RX 长度和输出矩形。内核只从该表选择 work 和 copy plan；请求没有 work count、work 数组、copy plan 指针或用户指定偏移。范围、加法、输出覆盖和固定 PARAM 布局须在生成校验中闭合，不能只以 C 文件可编译作为输入可信证明。

| 投影 ID | 固定节点 | `rows × k × cols` | work 数 | TX 逻辑长度 | RX 逻辑长度 | aggregate 逻辑长度 |
|---|---|---:|---:|---:|---:|---:|
| `ASR_STAGING_PROJECTION_OUT = 1` | `/out/MatMul_quant` | 32 × 2432 × 192 | 96 | 3,741,696 B | 256 B | 24,576 B |
| `ASR_STAGING_PROJECTION_FFN3 = 2` | `/feed_forward3/out_proj/MatMul_quant` | 32 × 640 × 192 | 96 | 989,184 B | 256 B | 24,576 B |

表中数值说明当前参考包，驱动和 HAL 消费生成常量。投影 ID 选择固定表，schedule hash 核对该表的精确版本；两者必须同时匹配。hash 不是用户 TX 的内容摘要，也不证明调用方权重、Tensor dtype、模型或完整部署包身份。A/B 和动态 Za 仍由上游按模型合同提供；运行时不把用户 TX 与参考捕获时的 `input_packets.bin` 作恒等比较。

## 3. UAPI 布局

沿用 Linux staging 的目标 little-endian ABI：显式定宽整数、`__aligned_u64`、无原生指针、`long`、物理地址或 DMA 地址。请求先清零，`header.size` 等于当前命令的精确结构大小，`version = 1`，`flags = 0`。SUBMIT 的 `reserved` 与输入 `token` 必须为 0；DISCARD 的 `reserved` 必须为 0。

QUERY 的 `capabilities` 增加 `ASR_STAGING_CAP_FIXED_SUBMIT = 1U << 2`，表示本文两条 staging 命令可用；该位不宣告硬件执行能力。QUERY 结构仍为 48 B，ALLOC/RELEASE 仍为 56/32 B。

| 命令 | ioctl 编码 | 结构 | 字节数 | 请求输入 | 成功输出 |
|---|---|---|---:|---|---|
| `ASR_STAGING_SUBMIT_FIXED` | `_IOWR(0xb7, 3, struct asr_staging_submit)` | `asr_staging_submit` | 104 | header、projection_id、schedule_sha256、tx/rx/aggregate 引用 | 同一请求字段与非零 token |
| `ASR_STAGING_DISCARD_FIXED` | `_IOW(0xb7, 4, struct asr_staging_discard)` | `asr_staging_discard` | 24 | header、token | 返回 0，无输出数据 |

`asr_staging_ref` 固定为 16 B，`handle` 位于偏移 0，`generation` 位于偏移 8。SUBMIT 的关键偏移如下；DISCARD 的 header/token/reserved 分别位于 0/8/16。

| SUBMIT 字段 | 字节偏移 | 字节数 |
|---|---:|---:|
| header | 0 | 8 |
| projection_id / reserved | 8 / 12 | 4 / 4 |
| schedule_sha256 | 16 | 32 |
| tx | 48 | 16 |
| rx | 64 | 16 |
| aggregate | 80 | 16 |
| token | 96 | 8 |

`schedule_sha256` 是 SHA-256 的 32 个原始摘要字节，按文本摘要每两个十六进制字符转换一字节，不是 64 字节 ASCII 字符串。三个引用表示从逻辑偏移 0 开始的完整原始 allocation；UAPI 不接受子区间或用户长度。已分配的逻辑长度必须恰等于固定表要求，不能用更大的 allocation 模拟合法 slice。

## 4. 校验、预留与不可变快照

驱动先在锁外复制完整有界请求并校验 header/保留字段，不在后续步骤重新读取可变用户描述。设备 `stage->lock` 串行化移除状态、全部文件注册表、map/pin 引用、池账本与唯一 staged job 槽。该锁是可睡眠 mutex；用户回执复制必须在锁外，避免缺页路径与 VMA 回调互相等待。

锁内依次完成以下条件与动作：

1. 设备未移除，投影 ID 已知，摘要与该投影的编译表完全一致。设备没有其他 pending 或已发布 staged job；同一设备的不同打开文件也不能各占一个槽，不隐藏排队。
2. 三个 handle 均可在本次打开文件的注册表查到已发布对象，generation 均为 1，角色依次为 TX/RX/AGGREGATE，逻辑长度精确匹配固定表。对象彼此独立，TX 的活动映射数为 0。RX 和 aggregate 由 staging 合同保持私有，唯一槽为空确保上述对象没有其他 job pin。ALLOC 尚未发布、别的打开文件、已 RELEASE 或错误 generation 均不能作为输入。
3. 用 checked arithmetic 计算完整 TX 快照的页对齐长度，检查单 buffer 上限和全局池剩余额度。元数据或 coherent allocation 失败须撤销已作的临时动作。快照采用与原 allocation 相同的实际 DMA device；其实际页对齐大小计入池账本。
4. 在同一设备锁内复制完整 TX 逻辑范围到驱动私有 coherent allocation，将页尾 `[logical_bytes, rounded_bytes)` 清零，再保留唯一槽和原始三份 pin。整个区间内无法重新映射或释放 TX。快照没有用户 handle 或 mmap cookie，也不加入可由用户查找的 allocation 注册表。
5. 只在已经复制的快照上核验 PARAM。当前表的每个 packet 前 8 B 为 PARAM：字节 0 是本次 Za，所有 work 的 Za 必须一致，字节 1–7 全为 0。Za 允许完整 `uint8_t` 范围，不固定为参考捕获时的 114 或 1。失败回滚；不能先检查原 TX 再复制来替代对接受字节的检查。
6. 为候选 job 分配单调非零 token，进入仅内核可见的 `PENDING_RETURN`，保持三份 pin、快照及池预留，再释放锁复制回执。

固定表、对象选择、快照字节和 PARAM 校验共同形成接受输入。此增量不验证每个 A/B 字节的数学来源，也不在内核重新实现 pack；HAL 的独立 packet oracle 仍需检查 operand padding、slot padding 和完整包字节。原始 TX 保留到 discard/close，不能因已有快照而提前释放。RX 与 aggregate 在本轮保持原字节，不发生输出写入或发布。

## 5. 回执发布与原子回滚

```text
EMPTY
  └─ 校验 + 唯一槽预留 + originals pin + 私有快照 + token ─→ PENDING_RETURN
PENDING_RETURN
  ├─ 锁外 copy_to_user 成功，重取锁确认设备仍有效 ─→ STAGED
  └─ copy_to_user 失败或设备移除 ─→ 回滚 ─→ EMPTY
STAGED
  └─ owner DISCARD_FIXED 或 owner 最终 file release ─→ EMPTY
```

`PENDING_RETURN` 已占设备唯一槽，也已计费；其他 submit 返回 EBUSY。此时 token 尚未发布，任何 DISCARD（包括 owner 猜中数字或另一个线程读到已复制的回执）均不得使用该 token。锁外复制成功后，驱动重取锁并检查移除状态，才发布为 `STAGED`。用户只在 ioctl 返回成功后消费 token；接受线性化点为锁内该次发布。

若复制失败或发布前设备已移除，驱动回收私有快照、撤销新增池计费、解除三份 pin 并释放唯一槽。原始 allocation 的身份、内容和已有状态不变；其他并发操作的独立效果不撤销。已消耗的 token 序号不回退。失败 ioctl 即使已向用户内存复制了部分或全部回执，该值也不是可用 token，不留下用户猜测即可接管的 job。

token 为每个设备实例的 u64 单调序列，0 无效，DISCARD 和文件关闭后不重复使用。序号达到 u64 上限后拒绝新提交，不能回绕到 0 或复用旧 token。token 只在当前设备实例、当前打开文件、当前已发布 job 三者同时匹配时有效；它不是跨移除/重新 probe 的全局持久标识。`dup` 共享同一 file context，独立 `open` 不共享 owner 身份。

## 6. pin、映射、discard、close 与 remove

| 操作 | 本轮行为 |
|---|---|
| 对有活动 VMA 的 TX 提交 | EBUSY；等待所有相关 map 引用归零后才能重试 |
| 对 pending/STAGED 所 pin 的原始对象 RELEASE | EBUSY，保留 handle、allocation 和账本 |
| 对已 pin TX 新建 mmap | EBUSY；不能借同一 fd/dup 的另一引用建立接受后写入通道 |
| owner DISCARD 当前已发布 token | 锁内销毁快照、减去快照计费、解除原始三份 pin、释放唯一槽；原始 allocation 仍由文件注册表拥有 |
| 旧 token、其他 owner、零 token 或 pending token DISCARD | ESTALE；不得影响当前 job、pin 或账本 |
| owner 最终 file release | 先清理其 pending/已发布 job 的持有资源，再销毁该文件剩余 allocation；不得清理其他文件的 job |
| 设备 remove | 锁内标记 removed 并封闭新操作；pending 回执发布失败并回滚，已发布 job 由 owner 最终 file release 清理 |

所有 new ioctl/mmap 在观察到 removed 后返回 ENODEV；remove 不抢先 free 仍被文件或 VMA 引用的 allocation。已打开文件持有 stage、DMA device 和通道等必要引用，最后引用退出才走原有释放路径。此处没有在途 DMA、callback 或 executor；该事实允许本轮私有快照直接回收，不能外推为真实执行时 close/remove 可跳过停止与同步。

文件描述符 close 与最终 file release 不同：`dup`、进行中的 ioctl 或 VMA 可能继续持有同一文件引用。既有 VMA 延迟释放语义继续生效。本轮禁止 mapped TX 提交，不意味着单次 close 已证明所有映射消失。动态 provider 解绑/overlay 的实际生命周期仍须专项板级验证。

## 7. 容量账本与当前 profile 的实际需求

设页大小为 `P`，`R(L) = checked_align_up(L, P)`。三个原始 allocation 已计费；一次固定提交还需增加 `R(TX)` 的私有 coherent 快照。没有其他 allocation 时，该 job 的最低 coherent 池需求为：

```text
originals = R(TX) + R(RX) + R(aggregate)
snapshot  = R(TX)
total     = 2 * R(TX) + R(RX) + R(aggregate)
```

QUERY `used_bytes` 包括已预留/已发布的原始 allocation 和 pending/STAGED 快照；不只统计用户可见 handle。快照也须满足 `max_buffer_bytes`。提交以锁内当前账本为准，不能依据先前 QUERY 推定仍有容量。原始 allocation、snapshot 分配及任何 checked arithmetic 失败均须在接受前拒绝。

| 投影 | P1-006 原逻辑总量 | 4 KiB 页的原三份计费 | 额外 TX 快照计费 | 最低 coherent 池总量 |
|---|---:|---:|---:|---:|
| out | 3,766,528 B | 3,772,416 B | 3,743,744 B | 7,516,160 B |
| ffn3 | 1,014,016 B | 1,019,904 B | 991,232 B | 2,011,136 B |

P1-006 的 `staging_budget_bytes = 4,194,304` 约束原始逻辑 TX slots、最大 RX Tile 和完整 aggregate；它没有计入第二份 TX coherent 快照或页对齐开销。因此 4 MiB 的实际 coherent pool 不足以接受 out，必须返回 ENOSPC；不能删减快照、忽略账本或静默修改 profile 来使其通过。上表依据本参考包及 4 KiB 页计算，运行时使用 QUERY 的实际页大小重新计算。容量配置的提高仍需目标 CMA 与系统内存证据，不由本表直接冻结板级池大小。

这些数值还不含 HAL 的普通内存 TX 快照、内核 job/表元数据、ORT、音频、线程栈及其他客户端分配。HAL 快照如在 submit 时仍存活，也须计入进程/系统峰值；它不计入 coherent pool。预算充足只允许尝试 coherent allocation，不能保证 CMA 的连续分配一定成功。

## 8. HAL 显式交接

`LinuxStagedJob` 构造继续完成三角色分配、TX 复制和 unmap；构造成功不隐式提交。新增显式 `submit_fixed()` 使用实例保存的固定投影 ID、schedule 摘要和三个原始引用，发送清零后的 104 B 请求。它须确认 fixed-submit 能力，拒绝同一实例重复持有 token，并只在 ioctl 成功且回执一致、token 非零后记录 token。错误回执不能作为有效接受证据。

`discard_fixed()` 只向同一 fd 交回当前 token，成功后清除本地 token；它不产生计算结果。析构/异常清理先尝试 discard，再按既有逆序 RELEASE/close 回收。discard 因设备移除等原因失败时，最终文件释放仍负责内核 job 清理，清理不能抛异常或覆盖首个错误。

HAL 仍不暴露用户 DMA 地址或提供逐 work 执行循环。一次 staging 构造可能在三份原始 allocation 可容纳时成功，而随后固定提交因额外快照预算返回 ENOSPC；调用方应按第 7 节规划完整峰值，不能将构造成功当作 submit 容量保证。

## 9. errno 与失败后状态

| errno | 本轮条件 |
|---|---|
| EINVAL | header/version/flags/保留位/输入 token 非法；未知投影或摘要不匹配；角色或精确逻辑长度不符；PARAM Za 不一致或保留字节非零；长度/对齐算术无效 |
| ESTALE | handle 为零、越界、未发布、已释放、跨文件或 generation 不为 1；DISCARD 的 token 非当前 owner 已发布 token |
| EBUSY | 设备已有 pending/STAGED job；输入对象仍被映射或 pin；RELEASE/mmap 试图访问已 pin 对象 |
| ENOSPC | 快照超单次/剩余池预算，或 token 序号耗尽 |
| ENOMEM | job 元数据或 coherent 快照分配失败 |
| EFAULT | 请求或回执用户复制失败；回执失败须完整回滚本次预留 |
| ENODEV | 操作或回执发布时设备已移除 |
| ENOTTY | 未实现命令或不匹配的 ioctl 编码 |

既有 mmap 的 EACCES、EINVAL 和后端限制继续遵循 Linux staging 合同。多项错误同时存在时，不承诺跨校验阶段的 errno 优先级；单一负例须得到本表对应结果。任意失败都不能启动硬件、发布有效 token、改写原始 TX/RX/aggregate 或遗留本次快照/pin/槽；序号消耗与独立并发操作除外。

## 10. 验收与证据边界

验证方从本合同、M3 schedule 和独立索引推导预期，不从驱动的接受结果反向生成 oracle。沿用 T-DMA-01/02/04，场景名用于本轮证据归档，不新增父需求编号。

| Test ID / 场景 | Requirement / S ID | 必须核验 |
|---|---|---|
| T-DMA-01 / `fixed_abi` | M00-IF-010/013、M05-IF-002；M5.S02 | ARM32/native 的 104/24/16 B 大小、8 B 对齐、关键偏移、ioctl 编码、清零字段和能力位 |
| T-DMA-01 / `fixed_table_identity` | M00-IF-007、M05-IF-002；M5.S02/S04 | 同源生成与来源 hash；坏 bundle 生成失败；两投影 ID+binary hash 精确匹配；无用户 work/copy plan 入口 |
| T-DMA-01/02 / `fixed_object_validation` | M05-IF-002、M05-TM-005/009、M05-IF-201；M5.S02/S03 | 跨文件/旧 handle/generation/角色/短长 allocation/活动映射拒绝；拒绝后原对象及账本不变 |
| T-DMA-02 / `fixed_snapshot` | M05-TM-009、M05-IF-201；M5.S03/S04 | 全逻辑 TX 快照相等、页尾零、PARAM Za 两端/跨 work 一致性/保留字节负例；只在快照上校验；pin 后 RELEASE 和新 mmap 拒绝 |
| T-DMA-01/02 / `fixed_budget_rollback` | M00-IF-012、M05-FR-002；M5.S03 | 原 allocation 与快照独立计费；不足/分配失败/PARAM 失败/回执 EFAULT 均完整回滚；4 MiB 对 out 不得假接受 |
| T-DMA-02/04 / `fixed_publication_race` | M05-TM-005/009、M05-FR-003；M5.S02/S03 | pending 占唯一槽但 token 不可用；回执缺页路径不持 stage lock；copy 失败或期间 remove 不发布；并发 submit 不隐藏排队 |
| T-DMA-02 / `fixed_token_cleanup` | M05-TM-005/009、M05-IF-201；M5.S02/S03 | token 非零单调、不回绕；跨文件/重复 discard 拒绝；discard 仅解 pin/快照；最终 close/remove 清理无泄漏或双 free |
| T-DMA-01/02 / `fixed_hal_handoff` | M05-IF-002、M05-TM-009；M5.S04 | 显式 submit/discard、binary hash、原始引用、能力位、回执核对和错误清理；staging 构造不隐式提交 |

主机 syscall 替身验证 HAL 参数、errno 传播和清理顺序。内核服务替身执行实际固定提交 C 源码，检查逻辑快照、清零和回滚。编译及 ABI 检查核对目标布局。真实 coherent 内容、VMA 拆分与并发、copy_to_user 缺页、CMA 账本和 remove 生命周期仍须在目标内核验收，未执行项记录 `NOT_RUN` 或具体 `BLOCKED` 原因。

每次验证使用新的 `reports/P3-002/<run_id>/`，构建产物放 `build/`。报告关联 requirement/S/test ID、输入/profile/schedule/生成表/源码 hash、环境、命令、退出码、日志和实际清理状态。本文定义本轮验收范围，不宣告 P3-002 整项、M5.S05～S08、G2 或部署完成；DMA 启停、epoch、deadline、输出有效性及 Custom Op 集成继续按原任务门槛交付。
