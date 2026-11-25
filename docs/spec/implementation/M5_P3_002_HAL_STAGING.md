# P3-002 固定工作表 HAL 与 Linux staging

2026-11-24 · M5.S04，衔接 M5.S02/S03 · C++11 · `offline_reference` · `deployable=false`

[公共接口合同](../00_INTERFACE_CONTRACT.md) · [M5 父规格](../05_SHARED_MEMORY_DMA.md) · [子模块实现](05_SHARED_MEMORY_DMA_IMPL.md) · [Linux staging UAPI](M5_P3_002_LINUX_STAGING.md) · [提交主机参考](M5_P3_002_SUBMIT_MOCK.md)

## 1. 范围与状态

本增量把 M3 的两份固定工作表接入 HAL。`PreparedJob` 在普通用户内存中拥有完整 TX packet 快照，`LinuxStagedJob` 通过真实 staging UAPI 分配 TX、RX Tile 和 CPU aggregate，并复制 TX。既有 C11 提交 mock 保留其独立生命周期验证用途。

本文描述构造阶段的数据准备和缓冲区分配。后续增量增加显式 `submit_fixed()` 和 `discard_fixed()`，用于保留或销毁内核私有快照。内核 executor 的实际 DMA 执行、结果交付和 ORT 接入仍按 M5 父规格验收。[固定提交增量](M5_P3_002_FIXED_SUBMIT.md)

| 配置 | 状态与适用范围 |
|---|---|
| P1-006 双投影的 shape、段表、work 顺序与包字节规则 | Fixed 于所选参考包，包状态仍为 `REFERENCE_READY`、`deployable=false` |
| 本文 C++ 接口与 Linux staging ABI v1 | Proposed，供 P3-002 离线及分配验证，不冻结生产 ABI |
| 真实 coherent 容量、provider armed/stop、完整部署身份与提交协议 | TBD，按 P3-004/006 和 P5 的证据验收 |

## 2. 同源元数据与固定输入

唯一输入为 [P1-006 参考包](../../../model/prepared/20261123-navigator-8x8-reference/manifest.json) 和其引用的 [profile](../../../configs/model_preparation/navigator_dma_8x8_reference.json)。生成器 [generate_hal_projection_tables.py](../../../scripts/model_preparation/generate_hal_projection_tables.py) 先调用 M3 `validate_bundle`，核验来源、manifest 清单、文件哈希、两份 canonical schedule 及容量，再生成构建目录中的 `hal_projection_tables.inc`。校验失败终止生成，不能回退到手写表。生成文件或同行清单记录 manifest/profile/schedule 的来源与 SHA-256。

生成表包含固定维度、段偏移和有效 K、work 顺序、TX slot/packet 长度、输出矩形、RX/aggregate 容量及 schedule hash。M/N 尾部和段布局压缩必须与每项原始 work 等价。C++ 运行时只从编译进来的两种 `Projection` 选择表，不接受调用方自定义 schedule 或 copy plan。

| 投影 | `rows × k × cols` | work 数 | TX 全部 slots | RX Tile | aggregate |
|---|---:|---:|---:|---:|---:|
| `Projection::out` | 32 × 2432 × 192 | 96 | 3,741,696 B | 256 B | 24,576 B |
| `Projection::ffn3` | 32 × 640 × 192 | 96 | 989,184 B | 256 B | 24,576 B |

表中数值仅说明当前包，实际实现消费生成常量。4 MiB profile 预算约束单 job 的 TX slots、最大 RX Tile 和完整 aggregate；页对齐开销、HAL 快照、驱动元数据及 ORT/音频占用另计。

[MatrixInputs](../../../ps/pl_hal/job_planner.h) 接收连续 row-major A 和 B，A 为 `const uint8_t*`，B 为 `const int8_t*`，Za 为每调用更新的 `uint8_t`。只接受所选投影的精确维度，`a_bytes == rows*k`、`b_bytes == k*cols`，且两指针非空。调用者保证这两个范围可读，并在构造结束前保持稳定。

C++ 指针类型是本接口的 dtype 边界，没有运行时 Tensor dtype、rank 或 stride 字段。M4 后续适配须先验证实际 Tensor 的 dtype、布局、形状和模型权重身份，再构造此输入。HAL 不从任意指针检测其原始类型，也不计算调用方 B 的权重 hash。`schedule_sha256()` 标识当前表，不能替代公共合同的完整部署身份校验。

## 3. PreparedJob 的字节合同

`PreparedJob(projection, inputs)` 先验证投影、精确维度、长度和指针，再按生成容量分配自有 TX vector。构造成功后不借用 A/B 指针；调用者修改或释放输入不会改变已准备字节。公开访问器只提供 TX 和 work 的只读视图，work 表及 schedule hash 由程序内静态生成数据持有。

每个 work 的包遵循 M3 的段表。

1. PARAM 首字节写入本次 Za，当前 8 B PARAM storage 的其余 7 B 清零。
2. 对每个 K 分片，先放 A 的 `[8,64]` row-major 字节，再放 B 的 `[64,8]` row-major 字节。A 的无效元素填 Za，B 的无效元素填 0；有效元素从固定 `m0/n0/k0` 对应位置复制，B 保留其有符号 8-bit 编码。
3. packet 段间 storage padding 及 packet 后至 slot 末尾的字节均清零。`tx().size()` 包含全部 slots；`Work::tx_bytes` 仅为实际 packet 长度。slot padding 和后续页尾均不进入 DMA packet。
4. 每次构造重新读取 A、B 和 Za。禁止复用上一次调用的动态 PARAM 或 operand 字节。

`work(index)` 返回固定 `tx_offset/tx_bytes/rx_bytes/m0/n0/m_valid/n_valid`。`copy_row(index, r)` 返回 `src=r*n_valid*4`、`dst=((m0+r)*cols+n0)*4` 与 `length=n_valid*4`，单位均为字节。两个接口都拒绝越界索引。`rx_bytes()` 是最大单 work RX 需求，`aggregate_bytes()` 是完整小端 INT32 输出需求。实际复制由后续内核 executor 在对应 work 成功后执行。

本包的两个真实投影整除 8×8×64。当前入口不接受新的尾部 shape；更换或扩展 shape 必须重新生成和核验参考包，不能由运行时临时拆包。

## 4. LinuxStagedJob 的准备顺序

[LinuxStagedJob](../../../ps/pl_hal/linux_staging.h) 每个实例以 `O_RDWR | O_CLOEXEC` 独占一个打开的 staging fd，默认设备为 `/dev/asr-staging`。实例不可复制，不暴露 fd、CPU 指针或 DMA 地址。`buffer(role)` 仅返回 handle、generation 和 mapped_bytes 的值副本。

构造执行以下顺序，任何失败都不产生可使用的实例。

1. 打开设备并 QUERY。每个请求先清零，再设置准确的 header size/version 和允许输入。回执须匹配 header，flags/reserved 为 0，具备 coherent 与 TX mmap 能力；`used_bytes <= pool_bytes`、`page <= max_buffer_bytes <= pool_bytes`。`page_shift` 须可由 host `size_t` 表示，且对应大小等于 `sysconf(_SC_PAGESIZE)`。
2. 在第一次 ALLOC 前同时预检 TX、RX、aggregate。对每个非零逻辑长度 L，以 checked arithmetic 求 `R = align_up(L, page)`，拒绝溢出和 host 不可表示的长度。三份 R 各自不超过单 buffer 上限，checked 总量不超过 `pool_bytes - used_bytes`。QUERY 只是容量快照，随后 ALLOC 仍以驱动账本为准。
3. 按 TX、RX、aggregate 顺序分配三个独立 allocation。ALLOC 传逻辑长度 L；回执的 role/length/header/reserved 须匹配请求，handle/generation 非零，mapped_bytes 精确等于预检 R，三个活动 handle 不重复。TX mmap offset 须非零且页对齐，私有 RX/aggregate 的 offset 必须为 0。offset 为 opaque byte cookie，HAL 不按 handle 推导它。
4. TX cookie 经范围检查后转为 64-bit `off_t`；构建启用 `_FILE_OFFSET_BITS=64` 并验证类型宽度。无法表示的 cookie 在 mmap 前拒绝。所有 allocation 成功后，只对 TX 执行 `mmap`，权限为读写、标志为 `MAP_SHARED`，长度精确为 TX 的 R。
5. 复制 `PreparedJob::tx()` 的完整 L 字节，将 `[L,R)` 页尾清零，随后立即 `munmap` 完整范围。RX 与 aggregate 不映射、不向用户发布内容。成功返回时实例持有 fd 和三个 allocation，没有活动 TX 映射。

该预检避免容量已知不足时发生部分分配；并发用户消耗池容量仍可使后续 ALLOC 失败，按回滚路径处理。完整 job 的 HAL TX 快照和 coherent TX 在复制期间同时存在，峰值内存账本须计入两者。

## 5. 生存期与不可变交接

| 对象 | 生存期与访问权 |
|---|---|
| 调用方 A/B | 由调用方拥有，保持可读且稳定到 PreparedJob 构造结束 |
| PreparedJob TX | 自有 host 快照，随 PreparedJob 释放；调用方须保证它在 LinuxStagedJob 构造期间存活且无并发赋值 |
| coherent TX | LinuxStagedJob 的 fd 注册表持有；仅复制窗口建立可写映射，构造成功后保留 allocation |
| RX Tile / aggregate | 同一 fd 下两个独立私有 allocation，本轮无用户读写接口 |
| StagedBuffer 值副本 | 不增加引用，不延长 allocation 生存期，实例销毁后不能再使用 |

LinuxStagedJob 构造完成后不再借用 PreparedJob，其 host 快照可以释放。销毁及构造异常均先撤销本实例映射，再按逆序尝试 RELEASE 已分配对象，最后关闭 fd；清理不抛异常，不覆盖首个失败原因。RELEASE 失败时由文件关闭路径处理尚存对象。若 munmap 持续失败，已有 VMA 引用仍按驱动合同延迟回收，close 本身不是映射已消失的证明。

用户态快照和及时 unmap 约束此 wrapper 的数据准备。内核固定提交还需确认 TX 无活动映射、建立私有快照并 pin 三类对象。后续运行提交另按 M5 定义建立执行期限与停止证明。[固定提交增量](M5_P3_002_FIXED_SUBMIT.md)

## 6. 错误模型

| 错误形式 | 条件 |
|---|---|
| `std::invalid_argument` | 未知 Projection、维度/字节数/空指针不符、空设备路径、非法 BufferRole 或 staging 长度无效 |
| `std::out_of_range` | work 或输出行索引越界 |
| `std::bad_alloc` / 标准容器长度异常 | host 快照分配失败或容器无法表示需求 |
| `std::system_error`，保留 errno | open、QUERY、ALLOC、mmap 或正常收尾 munmap 失败 |
| `std::system_error(EPROTO)` | 不符合本版本的能力、页大小、ALLOC 回执或映射 cookie |
| `std::system_error(ENOSPC)` | 三份页对齐需求超出本次查询的单 buffer 或剩余池容量 |

C++ 异常属于本轮进程内接口，不新增或冻结公共错误码。调用方可读取 operation 与 `error_code` 定位失败；清理不得把原始错误改成 RELEASE/close 的后续错误。本轮没有 DMA 或计算失败，也不把分配失败翻译成已完成的任务终态。

## 7. 验收与证据

测试预期从 M3 schedule、发布的 packet bytes 和独立字节索引推导，不从 HAL 输出反向生成。以下场景沿用既有 Test ID。

| Test ID / 场景 | Requirement / S ID | 验收点 |
|---|---|---|
| T-MODEL-02、T-DMA-01 / `fixed_pack` | M00-IF-006/008/009、M00-FR-004/005；M5.S04 | 两投影全部 192 个 work 的 TX 全 slots、每项 work、容量和 schedule hash 精确匹配 P1-006 |
| T-DMA-02 / `snapshot_repack` | M05-TM-005/009；M5.S04 | 修改或释放源输入后旧快照不变；新 A/B/Za 构造得到独立预期；覆盖 Za 两端与有符号 B 字节 |
| T-DMA-01 / `planner_reject` | M00-IF-013、M05-IF-002；M5.S04 | 未知投影、各维度不符、短/长 buffer、空指针及越界 work 均拒绝 |
| T-DMA-01 / `table_provenance` | M00-IF-007、M05-IF-002；M5.S04 | 生成前拒绝被篡改的 manifest/profile/schedule/包文件；输出可追溯到已核验输入 |
| T-DMA-01/02 / `staging_preflight` | M00-IF-010/012/013、M05-FR-002；M5.S02/S03/S04 | fake UAPI 核对清零请求、完整三角色预检、页对齐及总预算；不足时零 ALLOC，异常回执与 cookie 在 mmap 前拒绝 |
| T-DMA-02 / `staging_copy_cleanup` | M05-TM-009、M05-IF-201；M5.S03/S04 | 核对一个 CLOEXEC fd、三份独立分配、仅 TX 完整共享映射、全字节复制和零页尾、成功即 unmap、逆序释放；逐阶段失败无重复释放或遗漏 close |
| T-DMA-01 / `target_build` | M00-IF-013、M05-IF-002；M5.S04 | Linux native 构建执行；ARM32 cross-link 检查 UAPI 定宽布局和 64-bit 文件 offset 配置 |

测试记录还应注明清理系统调用本身失败时的实际资源状态，不能从 fake backend 的回收计数推断真实 VMA 或 CMA 行为。Linux fake UAPI 验证 syscall 参数与回滚；目标交叉链接证明构建兼容。真实设备的分配、VMA 引用及账本验收仍需板上运行，未执行时记录 `NOT_RUN` 或具体 `BLOCKED` 原因。

每次运行使用新的 `reports/P3-002/<run_id>/`，构建产物放 `build/`。报告关联 requirement/S/test ID、bundle/profile/schedule/生成表与源文件 hash、环境、命令、退出码和日志。本文不以测试存在宣告 PASS；P3-002 整项、M5.S05～S08、G2 和部署状态仍按原有验收条件推进。
