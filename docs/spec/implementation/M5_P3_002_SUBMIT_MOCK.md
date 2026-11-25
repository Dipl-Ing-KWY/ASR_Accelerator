# P3-002 — M5 提交预检与 Buffer 注册表离线参考

> v0.1 · 2026-11-24 · M5.S02 / M5.S03 首增量及 M5.S04 交接 · Portable C11 · `offline_reference` · `deployable=false`

导航：[公共接口合同](../00_INTERFACE_CONTRACT.md) · [M5 父规格](../05_SHARED_MEMORY_DMA.md) · [M5 子模块实现](05_SHARED_MEMORY_DMA_IMPL.md) · [开发计划](../../AGENT_DEVELOPMENT_PLAN.md) · [测试计划](../../verification/TEST_PLAN.md)

## 1. 交付范围与权威顺序

本增量用 Windows 可编译的 C11 模型验证固定工作表提交前的拒绝条件、受管理 Buffer 身份、角色访问权及对象生存期。它为 M5.S02 的校验、M5.S03 的注册表和 M5.S04 的不可变 PreparedJob 交接提供可执行参考。

行为权威仍为公共接口合同、M5 父规格及其子模块实现。本文将其中适用的行为限定到此次离线模型；[asr_submit_mock.h](../../../ps/driver/asr_submit_mock.h) 定义进程内函数签名和类型，[asr_submit_mock.c](../../../ps/driver/asr_submit_mock.c) 实现该模型。内部函数签名不冻结 `ps/include/asr_uapi.h`、ioctl 编号、ARM32 结构偏移或错误码。公共语义中的 `BufferSlice` 和带 device epoch 的 `JobToken` 仍以公共合同为准。

| 本轮可执行内容 | 所属范围 |
|---|---|
| 固定表身份及逐字段匹配、checked arithmetic、角色和范围预检 | M5.S02 的 host 校验子项 |
| 有界容量账本、owner/handle/generation、mapping refs、job pins、close 延迟回收 | M5.S03 的 host 注册表子项 |
| 全 job TX/RX/aggregate 容量校验、提交后不再借用调用者描述 | M5.S04 的交接约束 |
| WAIT_EXPIRED 不改状态；注入终态后的输出读取门控、取消和隔离模型 | T-DMA-02/04 的局部生命周期场景 |

模型只分配自身元数据，不分配模拟 payload 字节，不调用 coherent allocator、mmap、ioctl、DMAEngine、MMIO 或硬件。`alloc` 返回的是账本中的分配身份；`map` 增加模拟映射引用；`cpu_access` 只检查访问资格。三者均不返回 CPU/DMA 地址。

每个实例由一个调用者串行驱动，或由调用方在外部完整串行化；模型内部不实现锁、线程调度或 memory barrier。它不执行 work、复制输出、归约 TX/RX/PL 事件，不实现 job/work timer 或 provider 恢复。P3-002 整项、M5.S02/S03 的 Linux 实现、M5.S04 的实际 pack/HAL、M5.S05～S08 和 G2 的完成状态分别按原计划验收。

## 2. M3 输入与参考配置

固定表来自 M3 的 [8×8 双投影包](../../../model/prepared/20261123-navigator-8x8-reference/manifest.json) 及其受哈希校验的 `out/schedule.json`、`ffn3/schedule.json`。配置单源为 [navigator_dma_8x8_reference.json](../../../configs/model_preparation/navigator_dma_8x8_reference.json)。包状态为 `REFERENCE_READY`、`deployable=false`；已有包字节及数学验收见 [P1-006 报告](../../../reports/P1-006/20261123-navigator-8x8-reference/summary.md)，DMA 候选能力来源见 [P3-001 报告](../../../reports/P3-001/20261123-navigator-8x8-dma/summary.md)。

测试入口读取并核验 manifest/profile/schedule 后生成测试常量，不手抄另一套 work 表。真实包用例的 `identity[32]` 是对应 schedule 文件的 SHA-256 原始 32 字节，由生成器写入 fixture。模型将其视为不透明非零身份；测试装载器负责将其绑定到已核验的 M3 输入。C 模型本身不读 JSON、不计算 SHA-256，也不证明传入的 trusted table 来自部署包。生产装载器需在进入此边界前完成公共合同要求的全量部署身份校验。

| 模型字段 | M3 来源及语义 |
|---|---|
| `rows / cols` | `schedule.gemm.m / n`，本投影的完整 row-major INT32 输出尺寸 |
| `work_count` | 有序 `schedule.works` 的数量；一次实例固定一个投影表 |
| `tx_offset` | `work.tx_slot_offset`，相对于 TX slice 的字节偏移 |
| `tx_bytes / rx_bytes` | `work.input_bytes / output_bytes`，实际传输字节数 |
| `m0 / n0 / m_valid / n_valid` | 当前输出 Tile 的位置与有效矩形 |
| 传输对齐及长度、max works、staging 预算 | profile 的 `transport` 和 `capacities`；受测值由生成常量传入 |

输入的 slot padding 不进入 DMA packet。模型支持传输长度与地址对齐分别校验，不要求每个有效长度等于地址对齐的整数倍。M3 的完整 K 分片、PARAM 编码、padding 和动态参数语义仍由包校验器和 pack 参考负责。

本轮 row copy plan 由已核验的输出矩形唯一确定，局部行 `r` 满足 `0 <= r < m_valid`：

```text
src_bytes = r * n_valid * 4
dst_bytes = ((m0 + r) * cols + n0) * 4
copy_bytes = n_valid * 4
```

此公式只用于解释固定表的输出覆盖与后续 executor 交接。模型不接受用户自定义 copy 指令，也不执行这些复制。

## 3. 实例初始化与固定表校验

`asr_mock_create(caps, table)` 在创建实例时复制 caps、身份、维度和全部 work。成功后即使调用者改写或释放原 table/works，实例中的固定表也不变。

初始化须拒绝：

- 空指针、零 pool/staging/slot/work/传输容量，零维度或零 work 数，超过 `max_works` 的表，以及全零身份。
- 零对齐值或非 2 的幂的地址对齐；元数据分配大小不能以 host `size_t` 表示的配置。
- TX/RX 零长度或超过各自传输上限；TX offset 不对齐、加法溢出、有序区间重叠或倒退。
- 无效或越出完整输出的 Tile 矩形；`rx_bytes != m_valid * n_valid * 4`。
- 任意输出矩形重叠、覆盖空洞，或完整输出字节数/面积求和溢出。

输出矩形均在范围内、两两不重叠且面积和恰为 `rows * cols`，共同证明完整输出覆盖。仅验证最后一个地址在分配内不足以接受工作表。TX 区间允许 profile 中定义的 slot 间隙；它们的顺序与值在实例建立后不可改变。

初始化返回空指针表示配置非法或 host 元数据分配失败。此 API 不提供生产错误码细分。

## 4. Buffer 身份、角色与回收

### 4.1 身份域和容量

Buffer 的查找键为同一实例内的 `(owner, handle, generation)`。owner 是调用方提供的非零、唯一 file-context 标识；调用者在 close 后撤销该 ID，不能拿它创建新上下文。owner 不是进程凭据，C 模型也不是权限隔离边界。

handle 只在实例的有界 slot 表中有效；slot 重用递增 generation，旧 generation、零/越界 handle 和跨 owner 请求均拒绝。generation 耗尽的 slot 退役，不回绕到旧值。token 的 sequence 同样不回绕；耗尽后拒绝新提交。实例指针本身限定身份域，Buffer/token 不能跨实例使用。生产 u64 字段和 device epoch 的编码仍待 UAPI 冻结。

`allocated_bytes` 计入所有尚未回收的模拟 allocation，包括 close 后仍 mapped/pinned 的对象和隔离对象。`pool_bytes` 限制该总额，`buffer_slots` 限制对象数量；失败不得修改返回 Buffer 或已有账本。此计数不代表真实 CMA、RSS、分配粒度或系统内存压力证据。

### 4.2 分配角色与 CPU 访问

分配时固定 `TX`、`RX` 或 `OUTPUT` 角色，角色不可通过 submit 改写。三种角色必须使用三个不同的受管理 allocation；同一 allocation 的互不重叠子区间也不作为此参考实现的替代方案。

| 角色 | 映射及用户访问规则 |
|---|---|
| TX | 可模拟映射；无 pin/隔离时可读写，submit 接受后不允许 CPU 访问或修改 |
| RX | executor 私有；拒绝用户 map 和 CPU 访问，逐 work 复用由后续 executor 实现 |
| OUTPUT | 可模拟映射，永不授予用户写资格；只在该输出的 SUCCESS 被 `wait` 观察后允许读 |

`cpu_access` 要求匹配 owner/generation、对象未 close、存在 mapping，且没有 active pin 或隔离。映射引用只表示生存期，不自动赋予角色访问权。初始 OUTPUT、PENDING、FAILED、CANCELLED 和 ISOLATED 的输出均不可读。成功后的有效结果只覆盖该 job 经校验的 OUTPUT slice，不包含 allocation 中的前后空隙；调用者保存 `job_slices` 返回的范围并据此访问。此资格 API 只接收 Buffer 身份，不做逐次访问的 offset/length 检查。

`cpu_access` 不建立持续 CPU lease，不锁住后续调用。单调用者必须在访问完成后再提交；模型没有读者与 submit 并发的保护。接受后续 job 时立即撤销该 job OUTPUT 的旧可读性并 pin；另一个仍映射的旧成功输出可保持已取得的读资格，直到自身被释放、close 或用于新 job。

### 4.3 map、release 与 close

每次成功 map 增加引用，每次合法 unmap 归还一次；无映射时 unmap、旧 generation 和错误 owner 均拒绝。引用计数达到可表示上限时拒绝增加，不能回绕。

显式 `release` 在存在 mapping 或 job pin 时返回 BUSY，保留 handle 和账本；只有无引用时成功回收，随后原身份失效。close 将该 owner 的存活对象标为 closed，禁止它们的新 map、submit、release 和 CPU 访问，并对其 PENDING job 记录取消请求。close 不自行解 pin。无引用对象立即回收，其余对象在安全完成及最后 unmap 后回收。

close 后允许凭原 owner/handle/generation 归还已有 mapping。为离线检查终态，本模型仍允许观察原 token；这不表示真实 fd close 后还能发 ioctl，也不允许重新发布已 close 的 OUTPUT。

## 5. 提交前检查与接受点

`asr_mock_submit` 按如下逻辑完成一次提交；任何拒绝都发生在接受点前：

1. 校验调用参数、实例健康和 token 输出位置；PENDING job 存在时立即 BUSY，不排队；OFFLINE 实例拒绝新工作。
2. 身份和 work 数必须与可信固定表一致。按顺序逐字段比较每项 `tx_offset / tx_bytes / rx_bytes / m0 / n0 / m_valid / n_valid`；只看 hash、count 或范围均不足以通过。
3. 解析 TX/RX/OUTPUT 的 owner、handle、generation 和既定角色，检查三个对象各自有效、未 close、无 pin，且 allocation 互不相同。
4. 所有 slice 非空，用 `offset <= allocation_size` 且 `length <= allocation_size - offset` 校验边界；不得让 `offset + length` 自然回绕。TX/RX 的基址偏移满足 profile 的地址对齐，OUTPUT 满足 INT32 字节对齐。
5. TX slice 覆盖全部固定 packet spans；RX slice 至少容纳最大 `rx_bytes`；OUTPUT slice 长度恰为 checked `rows * cols * 4`。
6. checked `tx.length + rx.length + output.length <= staging_bytes`。本检查统计此次 job 的完整指定 slices；pool 账本另统计全部 allocation，二者不能互相替代。
7. 全部检查成功后，一次 pin 三个对象、记录 job owner 及原对象身份、撤销当前 OUTPUT 可读性、建立 PENDING job 并返回新 sequence token。

第 7 步是此串行模型的提交线性化点。此前失败不消耗 token、不覆盖前一终态、不撤销前一输出资格、不改变 mapping/pin，也不残留部分预留。返回 token 的 host 指针由调用方保证可写；真实 `copy_to_user` 失败后的内核安全取消不在此 C API 中模拟。

接受的工作计划使用实例自己持有的固定表，job 复制 TX/RX/OUTPUT 的 slice 描述并记录原 Buffer 对象身份，不在后续查询、wait 或完成处理中读取调用者的 request/works。`job_work(token, index)` 返回同一 job 的有界 work 副本，`job_slices(token)` 返回三份已接受的 slice 副本；旧 token、错误 owner 或非法 index 拒绝。查询副本不授予 CPU/DMA 地址，也不代表已经执行了 work。

## 6. WAIT、注入完成与输出发布

`wait` 是“等待期限已到时”的非阻塞观察接口，没有时间参数或内部时钟。PENDING 返回 WAIT_EXPIRED，并报告 PENDING；job、取消标记、三份 pin 和容量账本保持原状。重试 wait 不取消 job，也不延长执行期限。真实 job/work deadline 独立唤醒、组装期间超期和恢复监督属于后续 S06/S07。

`cancel` 只记录匹配 PENDING job 的取消请求，不立即发布终态或释放引用。`asr_mock_complete` 是测试后端注入**已经裁定的完成事实**的入口，仅接受当前 token 的 SUCCESS、FAILED 或 ISOLATED：

| 注入事实 / 既有状态 | 模型结果 |
|---|---|
| SUCCESS，无取消请求 | SUCCESS；解除 job pins，等待匹配 wait 取得输出读资格 |
| SUCCESS，已请求取消或 close | CANCELLED；解除 pins，输出无效 |
| FAILED | FAILED；错误优先于取消，解除 pins，输出无效 |
| ISOLATED | ISOLATED；设备置 OFFLINE，保留全部 pins/隔离账本，输出无效 |
| 已有终态后重复完成 | 保留原终态和引用状态，不发生二次回收或反转 |

SUCCESS/FAILED 的注入表示后端已证明不再访问相关对象；ISOLATED 表示无法证明停止。此假设是 mock 的输入前提，不能充当真实 DMA 停写、callback 排空、executor copy 退出或三方完成的证据。此模型没有从 ISOLATED 恢复为在线的入口；测试销毁整个模拟实例只释放元数据，不对应设备 reset 或安全 free。

输出资格需要成功 wait 的 acquire 语义：仅完成事实到达而尚未 wait，OUTPUT 仍不可读。wait 发布时必须匹配原 OUTPUT 的 owner/handle/generation，并确认对象仍存活且未 close。若安全完成后已自愿 release，随后同 slot 被新 generation 重用，旧 token 仍可观察历史 SUCCESS，但不得给新 allocation 授予读资格。

同一实例只保留当前 job 的 token/终态至下一次成功 submit。新提交使旧 token 查询无效，不得把它解析为新 job；它不会撤销另一个已由成功 wait 取得资格且仍存活的 OUTPUT。终态是否可查询与 Buffer 是否仍存在、是否可读是三个独立条件。

## 7. 验收用例与证据

可复跑入口为 [run_p3_002_submit_mock.py](../../../scripts/verification/run_p3_002_submit_mock.py)，独立 C 检查器为 [test_submit_mock.c](../../../tests/dma/mock/test_submit_mock.c)。测试期望依据本文、父规格和 M3 表语义推导；不能由实现结果生成 expected。下表沿用已有 Test ID，场景标签不新增 canonical requirement。

| Test ID / 场景 | Requirement / S ID | 验收点 |
|---|---|---|
| T-DMA-01 / `fixed_table_identity` | M00-IF-007/008/013/201、M05-IF-002；S02/S04 | 两个真实投影表可装载；身份/count/逐字段篡改拒绝；构造输入覆盖孔洞、重叠、越界及 arithmetic overflow |
| T-DMA-01 / `submit_preflight_atomic` | M00-FR-005、M00-IF-010/013、M05-FR-002、M05-TM-005；S02/S03/S04 | 零长、容量、对齐、角色和跨 owner 负例拒绝；失败前后 token/终态/映射/pin 一致 |
| T-DMA-02 / `registry_generation_refs` | M00-IF-010、M05-TM-009、M05-IF-201；S03 | 释放后旧 handle/generation 无效；映射或在途对象 release BUSY；重复 unmap/release 拒绝 |
| T-DMA-02 / `close_deferred` | M05-TM-005/009、M05-IF-201；S03 | close 后 pin/map 存活、仅合法归还；安全结束和引用归零后回收，无提前复用 |
| T-DMA-02 / `output_wait_gate` | M00-IF-011、M00-TM-001、M05-IF-201；S03/S04 | RX 私有、OUTPUT 不可写；SUCCESS 前及 wait 前不可读；复用输出撤销旧资格；历史 wait 不授权 recycled generation |
| T-DMA-04 / `immutable_metadata` | M05-TM-005、M05-IF-002；S02/S04 | 创建后修改源表、接受后修改 request/works，已接受计划和 pin 对象不变 |
| T-DMA-04 / `wait_expiry_cancel_isolate` | M00-TM-008、M05-TM-008/009、M05-IF-201；S03 及生命周期模型 | WAIT_EXPIRED 保持 pin；取消后注入成功得到 CANCELLED；错误/隔离优先；重复完成幂等；ISOLATED 持 pin 且拒绝新工作 |

所有测试结果以独立 run 的报告为准，本文不以用例存在宣告 PASS。运行记录至少包含 requirement/S/test ID、profile/manifest/schedule/生成 fixture 与源文件 hash、编译器及 host 环境、实际命令、退出码和日志。每次用新 `reports/P3-002/<run_id>/`，不覆盖旧证据；构建中间文件放 `build/`。

复跑从项目根执行，给出受核验包及新报告目录；`--cc` 可指向支持 C11 的 Windows clang/gcc：

```powershell
$mockRun = Get-Date -Format 'yyyyMMdd-HHmmssfff'
$mockCompiler = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang.exe'
python scripts/verification/run_p3_002_submit_mock.py `
  --bundle model/prepared/20261123-navigator-8x8-reference `
  --output-dir "reports/P3-002/$mockRun" `
  --build-dir "build/tests/p3_002_$mockRun" `
  --cc $mockCompiler
```

## 8. 下一交接与保留门槛

下一轮 Linux 实现接入时复用本轮接受/拒绝语义，并补齐实际 file context、coherent allocation/mmap、copy_from_user 有界快照、ARM32 定宽 UAPI 和 token device epoch。M5.S04 继续交付提交前准备完毕的全部 packets；M5.S05 唯一内核 executor 消费受核验固定表、进行三方完成后的 row copy，不能在 HAL 另起逐 work 调度器。

T-DMA-01 的 DMA 字节一致性、T-DMA-02 的真实关闭/回调/停写、T-DMA-04 的完成排列/独立 deadline/阻塞恢复均按各自范围保持待验。provider RX armed、长度证明、终止行为及板上 CMA/ORT/音频压力分别由 P3-004/005/006 补齐；TBD-04/05/07/09 不由本轮 host 结果关闭。
