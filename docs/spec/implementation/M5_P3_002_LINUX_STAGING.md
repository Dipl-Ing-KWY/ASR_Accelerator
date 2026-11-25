# P3-002 Linux coherent Buffer 与 staging UAPI 草案

2026-11-24 · M5.S02/S03 · `deployable=false`

[M5 父规格](../05_SHARED_MEMORY_DMA.md) · [子模块实现设计](05_SHARED_MEMORY_DMA_IMPL.md) · [提交主机参考](M5_P3_002_SUBMIT_MOCK.md) · [构建与验证记录](../../../reports/P3-002/20261124-linux-staging/summary.md)

## 1. 适用范围

本草案实现 Linux 中的 staging Buffer 分配、TX 映射和回收。用户通过 `/dev/asr-staging` 调用 QUERY、ALLOC、RELEASE 和 `mmap`。S02 维护设备入口与请求校验，S03 管理经页对齐的 coherent allocation，S01 提供 DMAEngine 通道及真实 DMA device。提交、执行、输出发布及 deadline 仍按 M5 父规格推进。

TX 映射服务于准备阶段。固定 staging 提交要求关闭所有 TX 映射，随后在内核建立私有 coherent 快照和三份 pin。RX 和 CPU aggregate 对用户保持私有，后续输出读取须落实 SUCCESS 发布与 acquire。[固定提交增量](M5_P3_002_FIXED_SUBMIT.md)

## 2. 通道、设备与容量

草案 OF compatible 为 `asr,navigator-staging-v1`。测试集成节点通过 `dmas` 与 `dma-names = "mm2s", "s2mm"` 引用匹配 XSA 和设备树中的两条通道。两条通道均须成功获取，且 `dmaengine_get_dma_device()` 返回同一非空 DMA device。该设备须满足 `dma_can_mmap()`。设备引用与通道一起持有，实际分配、映射和释放使用同一 DMA device。设备节点权限为 `0600`。[Linux DMA API](https://docs.kernel.org/core-api/dma-api.html) · [DMAEngine client API](https://docs.kernel.org/driver-api/dmaengine/client.html)

配置须给出 u32 类型的 `asr,pool-bytes` 和 `asr,max-buffer-bytes`。单次分配上限至少为一页，且不超过池容量。池账本累计已预留和已发布分配的实际页对齐字节数。页大小由 QUERY 返回，池配置与实际 CMA 可用容量由目标环境核验。P1-006 的 4 MiB 逻辑 staging 预算继续用于作业包，coherent pool 还须计入实际页对齐和并发分配。

启用前需要匹配的 DMA provider 及板级设备树。运行时 provider 解绑和动态 overlay 变更仍待专项验证。设备对象的引用可以延长对象生存期，provider 的资源停用条件须由后续板级集成核对。

## 3. UAPI 布局与错误

草案以目标 little-endian Linux ABI 为准。共享头使用 `__u32`、`__u16` 和显式 8 字节对齐的 `__aligned_u64`，结构不含指针、物理地址、DMA 地址或原生 `long`。调用方须先清零结构，再填 `header.size/version` 及允许的输入字段。header 的 size 必须等于该命令当前结构大小，version 为 1，flags 为 0。草案布局待 TBD-07 冻结。[UAPI 头](../../../ps/include/asr_uapi.h) · [Linux ioctl ABI 约定](https://docs.kernel.org/driver-api/ioctl.html)

| 命令 | 结构大小 | 输入 | 成功返回 |
|---|---:|---|---|
| QUERY | 48 B | header | coherent/TX mmap 能力、page_shift、池上限、账本用量和单次上限 |
| ALLOC | 56 B | header、role、length_bytes | 页对齐大小 mapped_bytes、handle、generation 和 TX mmap_offset |
| RELEASE | 32 B | header、handle、generation | 0 |

输出和保留字段在请求中须为 0。对私有 RX 与 CPU aggregate，ALLOC 的 mmap_offset 为 0，mapped_bytes 仍报告计费的对齐大小。handle 与 generation 作用于打开文件的注册表，重复打开设备建立独立注册表。句柄在模块生存期内单调分配并在 31 位上限饱和，generation 为 1。调用方将身份和映射偏移视为不透明值。文件描述符的复制共享同一个打开文件和注册表。

| 错误 | 条件 |
|---|---|
| EINVAL | 格式、版本、保留位、角色、零长度、主机可表示长度或映射范围无效 |
| ENOSPC / ENOMEM | 配置容量或句柄耗尽 / 元数据或 DMA coherent 分配失败 |
| ESTALE | 未发布、已释放或属于其他打开文件的句柄或 cookie，或 generation 不匹配 |
| EBUSY | 显式释放仍被 VMA 引用的 allocation |
| EACCES | 试图建立可执行映射，或伪造私有角色的有效映射 cookie |
| EFAULT / ENODEV / ENOTTY | 用户数据复制失败 / 设备已移除 / 命令不存在 |

## 4. 分配、映射和回收

1. 驱动先在锁外复制和校验用户请求。校验页对齐加法与 `size_t` 范围后，按对齐后的实际长度检查单次和全局池预算。coherent 分配及尾部填充清零。
2. 注册表先保留不可查找的槽并计费。锁外复制 ALLOC 回执，随后在锁内发布句柄。复制失败或期间设备移除时回滚分配和账本。调用方只在 ioctl 成功后消费回执。用户复制不占用 VMA 回调所需的互斥锁。
3. TX 映射以打开文件和 opaque byte offset 定位 Buffer。只接收共享的完整页范围。驱动清除 `VM_MAYEXEC` 并设置 `VM_DONTEXPAND`、`VM_DONTDUMP` 和 `VM_DONTCOPY`，DMA 映射接口收到分配内页偏移 0。
4. 初始 VMA 建立时加引用，VMA 拆分等产生新实例时由 `open` 增加，销毁时由 `close` 归还。驱动在 `dma_mmap_coherent()` 调用前记录 `vm_ops` 与 `vm_private_data`。目标 Linux 6.12 的内存管理层会预置空回调表，保留该表的 DMA 后端允许驱动接管所需的 VMA 生命周期。如果 DMA 后端更改任一指针，驱动保留后端状态并拒绝该映射，保守持有 allocation 至文件最终关闭。[实板验证](../../../reports/P3-002/20261124-target-staging/summary.md)
5. 显式释放须等映射引用归零。文件描述符关闭后，VMA 持有的文件引用可让已有映射继续存活。最后一个文件引用消失时销毁该注册表和剩余分配。设备移除后停止新操作，已打开上下文保留必要的设备、通道和 allocation 引用，按同一路径延迟回收。

## 5. 子项验收

| 范围 | 需求及测试 |
|---|---|
| 定宽布局和错误拒绝 | M00-IF-010/013、M05-IF-002，T-DMA-01 的 ABI/入口子项 |
| allocator 设备身份、预算与回滚 | M00-IF-012、M05-IF-001、M05-FR-002，T-DMA-01/02 |
| 映射角色、VMA 引用和回收 | M05-TM-005/009、M05-IF-201，T-DMA-02 的主机构建及板上运行子项 |

可通过独立 smoke 的 `--abi-only` 在 Linux 主机检查精确大小、关键字段偏移和 ioctl 编码。设备模式核对查询、非法请求、TX 页对齐/清零/映射权限、私有角色、跨文件/旧句柄、拆分 VMA、最后 unmap 回收及 ALLOC 输出复制失败回滚。计费检查须独占设备分配活动。真实 DMA 工作流、三方完成和停写继续在 P3-004 验证。[独立 smoke](../../../tests/dma/board/p3_002_staging_smoke.c)
