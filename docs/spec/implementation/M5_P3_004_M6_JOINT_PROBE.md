# P3-004 M5 / M6 三方完成联合探针

> 2026-11-24 · `navigator-m6-joint-v1` · test-only · `deployable=false`
>
> 本文定义临时板级测试固件和 Linux 内核探针的行为。采用 `m6-control-synthetic-v1` 的两项固定 work，经真实 Simple AXI DMA 执行 16→8、21→13 字节前缀复制，验证 RX armed、M6 START 接受见证、独立 TX/RX/PL 完成和取消恢复。它不接入真实模型、生产异步 job ioctl、Custom Op 或音频。

导航：[公共合同](../00_INTERFACE_CONTRACT.md) · [M5 父规格](../05_SHARED_MEMORY_DMA.md) · [M5 子模块](05_SHARED_MEMORY_DMA_IMPL.md) · [M5 host 提交参考](M5_P3_002_SUBMIT_MOCK.md) · [已有物理回环](M5_P3_004_DMA_LOOPBACK.md) · [M6 合成配置](M6_P3_003_CONTROL_PROFILE.md) · [测试计划](../../verification/TEST_PLAN.md)

## 1. 本次边界与进入条件

本次覆盖 M5.S01/S03 及 S05～S07 的有限联合探针子项，消费 M6.S01～S06 的合成控制面。M7 位置使用独立的、小型 store-then-send AXIS stub；不以该 stub 验收实际 M7 parser/RAM/compute/output 实现。原有 P3-004 直连回环的板测证据继续有效，但其旧 bitstream/overlay 不能用于本合同。

板级集成负责人拥有本次唯一开发板操作权，只临时加载新固件和 overlay，不修改启动介质。进入前记录当前固件、overlay、模块、内核和恢复方法。旧 `asr_staging`、直连回环探针及任何同资源 consumer 必须退出并已完成安全停机；不得并行占用或强制解除仍有引用的驱动。

本合同采用已审查内核 `6.12.40-xilinx-g31626ef92ff1`、ARM32 `armv7l`、DMA provider `xilinx-vdma` / compatible `xlnx,axi-dma-1.00.a`。固定内核 commit 为 `31626ef92ff11f9d3dee01926720572666fcc65a`；provider 源码 SHA-256 为 `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。本地审查副本为 `build/board/p3_001_boot_image_audit/xilinx_dma.c`，本次已重新核对该 hash。provider/内核变化时须重新审查，不能自动继承旧停止证据。

构建与板测分别记录 M6 profile SHA-256、生成 C/SV 产物、stub/wrapper/BD/DT、bitstream、模块、编译器/vermagic 和 provider hash。磁盘文件 hash 与 FPGA Manager `operating` 不是运行中硬件身份的完整证明；须同时保存加载记录、fixture 硬件身份读回和 M6 身份读回。

## 2. 固定测试拓扑、地址和时钟

```text
PS M_AXI_GP0 -> control interconnect -> AXI DMA S_AXI_LITE
                                  -> M6 control AXI-Lite
                                  -> test AXI GPIO (local reset + fixture feedback)
DDR <- PS S_AXI_HP0 <- data interconnect <- DMA MM2S / S2MM memory masters
DMA M_AXIS_MM2S -> m6_joint_axis_stub -> DMA S_AXIS_S2MM
M6 work_req/rsp/fault/cancel/quiescent/count monitors <-> stub
```

| 项目 | 本合成板级选择 |
|---|---|
| Device / DDR | 领航者 XC7Z020CLG400-2、已验证 PS 配置、1 GB DDR 地址范围 |
| DMA control | `0x40400000`，64 KiB；Simple、32-bit 地址、64-bit AXIS、DRE=0、BTT=16 bits |
| M6 control | `0x43C00000`，64 KiB；寄存器完整本地 offset 见 M6 profile |
| Test GPIO | `0x43C10000`，64 KiB；双通道，无 GPIO IRQ；仅本探针拥有 |
| clock | PS FCLK_CLK0，选择 100 MHz；GP0/HP0 ACLK、两条 DMA 数据时钟、DMA AXI-Lite、interconnect、GPIO、M6/stub 同域 |
| global reset | `proc_sys_reset`，来自 FCLK_RESET0_N；保持已验证 active-low 外部 reset / active-high auxiliary 设置 |
| local reset | GPIO channel1 output bit0，高有效；与 global `peripheral_reset` OR，只送 M6 + stub |
| DMA IRQ | concat In0=MM2S、In1=S2MM；DT `<0 29 4>` / `<0 30 4>` |
| M6 IRQ | concat In2=M6 irq；DT `<0 31 4>`，level-high |

100 MHz 是本次构建选择，实际实现后时序与生成时钟报告须独立验收，不是生产频率冻结或已测吞吐。DT 中的 29/30/31 是 GIC SPI 编码，不是 Linux 动态 IRQ 编号；驱动通过设备资源取得 IRQ。

建议独立 consumer compatible 为 `asr,navigator-m6-joint-v1`，同一 consumer 的 `reg-names` 区分 `m6` 与 `fixture`，`dma-names` 为 `mm2s`、`s2mm`。不能让通用 GPIO 驱动和本探针同时拥有 fixture MMIO。两条 DMA 仅经 `dma_request_chan()` 独占获得；DMAEngine provider 始终是 DMA 寄存器的唯一写者。

GP 地址到 M6 的边界必须显式处理物理基址：对被分派的 `0x43C00000..0x43C0FFFF` 请求传入完整 32-bit 本地 offset，不能只截低地址位制造 alias。M6 本地 `0x00010020` 仍非法。地址重定位和窗口检查由板级 wrapper/interconnect 的可复现配置证明，M6 自身不能假设物理地址已被截断。

## 3. 独立 fixture 身份与可观察局部复位

M6 继续使用原合成 profile 的 IP_ID/ABI_VERSION/BUILD_ID/CONFIG_ID；不覆盖其中 BUILD_ID 来伪装为新 profile。本板级 fixture 另有 `FIXTURE_ID=0xF6000400`。其 bit0 留作局部复位反馈：

```text
probe_status = (FIXTURE_ID & 0xFFFFFFFE) | local_reset
released = 0xF6000400
asserted = 0xF6000401
```

| GPIO 配置/offset | 行为 |
|---|---|
| channel1 | `C_GPIO_WIDTH=1`、`C_ALL_OUTPUTS=1`、默认输出 0；输出 bit0 直接作为同 FCLK 的 local_reset |
| channel2 | `C_GPIO2_WIDTH=32`、`C_ALL_INPUTS_2=1`、`C_IS_DUAL=1`；输入连接 wrapper 的 probe_status |
| `+0x00` GPIO_DATA | 仅用完整 32-bit `writel(0/1)` 控制 reset；不以其读值证明输出 |
| `+0x08` GPIO2_DATA | 读取 `0xF6000400/401`，同时证明 fixture 身份和实际输出反馈 |

GPIO 本身和其控制 interconnect 只受 global reset，不能受 local_reset，否则软件无法释放复位。M6/stub 的局部 reset 已在同域，不增加未知 CDC。其同步释放和 reset_done 门控按 M6 profile 执行。

AMD PG144 明确 GPIO_DATA 的输出位读回为零，输入位读输入引脚；因此本探针用 GPIO2 输入回接，不把写 GPIO_DATA 后读零当成复位已释放证据。GPIO2_DATA 的 offset 为 `0x08`；固定方向配置不依赖可能未实现的 TRI 读回。[PG144 GPIO_DATA](https://docs.amd.com/r/en-US/pg144-axi-gpio/AXI-GPIO-Data-Register-GPIOx_DATA) · [PG144 Register Space](https://docs.amd.com/r/en-US/pg144-axi-gpio/Register-Space)

安全局部复位序列为：确认两方向 DMA 已停且 callback 已同步 → 写 GPIO_DATA=1 → 只读 GPIO2_DATA，确认 `0xF6000401` → 写 GPIO_DATA=0 → 读 GPIO2_DATA，确认 `0xF6000400` → 再访问 M6，检查 reset 后状态。局部 reset 有效时 M6 AXI-Lite frontend 不接受请求，禁止在此期间读取 M6 CSR，以免 CPU MMIO 等待永不返回。

释放后要求四项 M6 ID 与生成常量匹配，STATUS/IRQ_STATUS/IRQ_ENABLE/ERROR_CODE/ACTIVE_TAG/两个 byte count 均为 0。配置寄存器和 cycles 也须为 0；HI 首次 LO 前为 0。GPIO 反馈不能证明外部 DDR 已停写，顺序中的 DMA 停止门槛不可省略。

## 4. AXIS stub 的确切接口与包规则

模块名 `m6_joint_axis_stub`。全部端口位宽和方向如下，工作侧名称与 M6 profile 直接连接：

| 端口组 | 相对 stub 的方向/宽度 |
|---|---|
| `clk_compute`, `rst_compute` | input，1 |
| `work_req_valid` / `work_req_ready` | input / output，1 |
| `work_req_tag`, `work_req_block_id`, `work_req_shape_id`, `work_req_work_id`, `work_req_expect_in_bytes`, `work_req_expect_out_bytes` | input，32 |
| `work_rsp_valid` / `work_rsp_ready` | output / input，1 |
| `work_rsp_tag`, `work_rsp_in_bytes`, `work_rsp_out_bytes` | output，32 |
| `cancel_req` | input，1，持续电平 |
| `m7_fault_valid`, `m7_quiescent` | output，1 |
| `m7_fault_tag`, `m7_fault_code` | output，32 |
| `m7_in_fire`, `m7_out_fire` | output，1，真实外部 AXIS 握手 |
| `m7_in_keep`, `m7_out_keep` | output，8，对应真实 AXIS keep |
| `s_axis_tdata`, `s_axis_tkeep`, `s_axis_tvalid`, `s_axis_tlast` | input，64 / 8 / 1 / 1 |
| `s_axis_tready` | output，1 |
| `m_axis_tdata`, `m_axis_tkeep`, `m_axis_tvalid`, `m_axis_tlast` | output，64 / 8 / 1 / 1 |
| `m_axis_tready` | input，1 |

stub 只保存 3×64-bit 输入字，不需要 DDR 地址或计算引擎。复位和 reset_done 前 ready/valid 均为 0；IDLE 的 work_req.ready 只在无 pending response、无 fault/cancel、quiescent 时为 1。没有 work 时 AXIS input ready=0。接收完整 work 后固定 tag/ID/长度，不在下一工作前使用旧存储内容。

只接受原 M6 表的两项组合：

| 行 | 输入 AXIS | 输出 AXIS / 数学 |
|---|---|---|
| SYNTH_FULL，16→8 | 2 beats；keep=FF,FF；last=0,1 | 第一个输入字节区间 `[0,8)`；1 beat keep=FF,last=1 |
| SYNTH_TAIL，21→13 | 3 beats；keep=FF,FF,1F；last=0,0,1 | 输入前缀 `[0,13)`；2 beats keep=FF,1F；last=0,1 |

数据 lane 使用小端 byte 顺序。无输出 beat 可在完整输入长度及最终 TLAST 校验之前呈现；末个输出 beat 的无效高 byte lane 置 0。所有有效输出字节逐字节等于输入前缀，不执行卷积、MatMul、量化或复制完整输入。

每次 input fire 累加 popcount(TKEEP)，检查中间 keep 全 FF、末拍低位连续 keep、实际计数等于静态输入长度时且仅此时 TLAST=1。零 keep、孔洞、短包、长包、早/缺 TLAST、超过三字存储或不匹配的请求身份/长度均立即报 `ERR_M7_INPUT`，tag 为当前被接受请求；不返回成功 work_rsp、不输出半包。请求校验错误只用于 stub 自检，正常 M6 已在发请求前拒绝这些配置。

输出 payload/keep/last 在 valid&&!ready 时完全保持。最后输出 beat fire 后，最早在 post 呈现 work_rsp；响应 tag/实际输入/输出计数保持至握手。RESP 中 quiescent=0；响应被消费后才返回无上下文 IDLE/quiescent=1。M6 再按 success_pending 规则发布 DONE。

cancel/fault 后进入持续 DROP：不接受新 work、不创建新输出 beat、取消内部正常 response，AXIS 输入 ready=1 接收并丢弃至 DMA 停止或域 reset。已呈现的外部输出若当拍 fire 仍计数，若 stall 则继续保持；只有此 beat 被接收或协调硬复位才能清 valid。输出 pending 清空、无旧响应/内部状态后可 quiescent=1，drop-only 输入并不阻止它。DROP 不因 quiescent 自动恢复，只在 M6+stub 共同局部 reset 后重启。

## 5. 内核 executor、完成对象与 IRQ

探针是独立 test-only 内核模块，只有一个执行上下文按固定用例表操作硬件；不向用户提供可变工作表或隐藏队列。模块需显式 opt-in 和唯一 run_id，模块加载成功不等于测试通过。生产提交 ioctl、异步 token API、文件 close/remove、永久阻塞恢复监督与完整 job 聚合仍按原任务继续。

所有 descriptor callback 对象、事件位图、epoch/work/tag/cookie、coherent buffer 和模块引用在 issue 前建立。callback 可先于 issue 返回到达。TX/RX callback 只锁存自身结果/身份、增加诊断、唤醒 executor，不复制输出、不清 M6、不终止 DMA。两个通道来自同一非空 DMA device，coherent 分配/释放均使用该 device，并在整个异步生命周期持有引用。

M6 使用独立 level-high IRQ。开始 work 前注册 ISR、清旧事件、写 IRQ_ENABLE=7 并读回。ISR 读取 IRQ_STATUS/STATUS/ACTIVE_TAG/ERROR_CODE/byte counts，保存不可变原始快照，再写 IRQ_ENABLE=0 屏蔽本控制器并唤醒 executor；busy 期间禁止非零 strobe W1C。ISR 不做 DMA terminate、不等待自己退出、不修改硬件 tag，不把其他 work 的中断记入当前位图。

正确 M6 完成必须有匹配当前 epoch/tag 的实际 IRQ 观察，且后续确认 `STATUS=0x2`、IRQ_STATUS 的 DONE=1、ERROR/ABORTED=0、ERROR_CODE=0。STATUS.ERROR 即使 BUSY=1 也立即进入恢复。bounded polling 只用于 RX armed、START 接受和最终状态复核；不能以 polling 看到了 DONE 冒充本轮 M6 IRQ 场景通过。正常 work 的最终 IRQ_ENABLE 可为 ISR 屏蔽后的 0。

ISR 与进程上下文的回写按固定所有权串行化：ISR 只允许屏蔽 IRQ_ENABLE=0；W1C、配置、START/ABORT 和下一 work 的 IRQ_ENABLE=7 由 executor 持有。退休旧 work 时，executor 先屏蔽 M6，再在所有 spinlock 外 `synchronize_irq()` 并同步旧 DMA callback，保存/退休旧对象；确认非 busy 后 W1C 旧事件并读回零；完整发布新对象及身份后才启用 IRQ=7。ISR 从不重新使能 IRQ。这避免旧 ISR 的迟到屏蔽写覆盖下一 work 的 IRQ_ENABLE=7。事件快照和当前对象切换由同一个短 irqsave 锁保护，MMIO 等待、terminate 和 synchronize 不在该锁内；恢复只短暂取得配置 guard 封闭新编程，不持锁等硬件。

所有事件按同一锁裁决：错误 > 显式取消 > 执行 deadline 到达 > 三方成功；已有终态不可改写。只有 TX、RX、PL 三个独立成功位都成立，且当前身份、byte counts、DMA 原始状态及实际长度均正确，才可检查/复制 RX。两个事件的任意组合均保持 pending。真实板上记录实际到达顺序；全六种到达排列、重复/旧事件的可控注入属于 host/RTL 定向覆盖，不能从一次板测宣称全部覆盖。

## 6. 固定数据、内存保护与用例

本轮按 FULL、TAIL、NO_TX_TIMEOUT、RETRY 顺序执行。HOST_TAG 在本次 device epoch 内依次 1、2、3、4，不复用。重试另启新 epoch；保留旧对象直到其引用清零。M6/stub 仍只认识原始 32-bit tag，完整 epoch 由内核持有。

每用例输入 byte pattern 为：

```text
pattern(i, tag) = ((i * 37 + 19) XOR (i >> 3) XOR tag) AND 255
```

i 从 payload 字节 0 开始。tag 的差异使 RETRY 与先前 TAIL 的期望输出不同，能识别旧输出残留。独立检查器从公式和静态长度推导，不能从 RX 生成 expected。

TX/RX 为两个独立、至少 96 bytes 的 coherent allocations；DMA 起点均为 allocation+8，地址按 8 对齐。全块先填 `0xA5`，仅 TX 的输入有效区填 pattern。RX capacity=`ALIGN(output_bytes+32,8)`，始终大于输出，末端至少保留 32 bytes guard。长度、地址加法、末地址和 32-bit DMA mask 均先做溢出/范围检查。

| 用例 | 固定 work / tag | TX bytes | RX capacity | 预期实际输出 |
|---|---|---:|---:|---:|
| FULL | SYNTH_FULL / 1 | 16 | 40 | 8 |
| TAIL | SYNTH_TAIL / 2 | 21 | 48 | 13 |
| NO_TX_TIMEOUT | SYNTH_TAIL / 3 | 不提交 MM2S | 48 | 不完成；RX 全块 poison |
| RETRY | SYNTH_TAIL / 4，新 epoch | 21 | 48 | 13 |

正常成功检查整块 TX/RX：TX 有效区未被修改，其余全为 poison；RX 前缀 8 bytes、输出后的 capacity 尾区及 capacity 外 guard 均为 poison，RX 有效区精确等于输入前缀。CRC/hash 只可作辅助，不替代逐字节和 guard 校验。RX 仍归设备拥有或恢复未完成时 CPU 不读取 payload。

正常 work budget 为 2000 ms；NO_TX_TIMEOUT 为 50 ms；RX armed 与 START witness 各最多 100 ms 且受剩余 work deadline 限制；停止读回最多 1000 ms。这些是显式测试参数，不冻结生产 deadline。每个 work 的绝对 deadline 从 executor 接受该用例开始，包括配置、启动和结果检查；独立 timer 或基于绝对剩余时间的内核超时等待必须在无任何 IRQ 时仍唤醒。NO_TX_TIMEOUT 在期限前必须已取得 RX armed 和 START 见证，否则是用例准备失败而非预期超时通过。

## 7. RX armed → START 见证 → MM2S

第一次提交前，两方向 DMA 均应 `RS=0, RESET=0, HALTED=1, SGIncld=0` 且无硬件错误；provider 申请后的两方向 IOC/ERR interrupt enable 必须已设置。正常 work 间允许 DMA 保持运行但 IDLE；不为每次正常包无条件 reset。

每次执行顺序为：

1. 确认上个 work 的 callback/ISR 已退出，保存诊断，在非 busy 时 W1C 清旧 IRQ_STATUS 并读回 0、STATUS=0；为新 work 建立对象和 pin，初始化事件、deadline、输入和 RX poison。
2. 用生成头写 BLOCK_ID、SHAPE_ID、WORK_ID、HOST_TAG、EXPECT_IN_BYTES、EXPECT_OUT_BYTES，逐项 readl 核对 shadow 值。启用 IRQ mask=7。此时不写 START。
3. prep/submit/issue S2MM，安装 callback_result，检查 cookie。通过 provider 读回证据确认 RX armed；不能拿 issue 返回、sleep 或 residue=0 代替。
4. 写 COMMAND=START，按平台 ordering 读 ACTIVE_TAG 和 STATUS。当前唯一 tag 匹配，且 BUSY 或对应 sticky 状态存在，才表示 START 已接受。ERROR/ABORTED 立即失败并恢复；本 stub 在收到输入前不可能 DONE，若此时 DONE 则记录协议异常。
5. 重新在配置保护域检查未 RECOVERING、未取消且未超期，再 prep/submit/issue MM2S。NO_TX_TIMEOUT 在本步故意不提交 TX，等待其绝对 deadline。
6. 阻塞等待 TX/RX/M6 IRQ 事件，按第 5 节归约。等待 RX armed/START witness 时不持恢复所需的 config guard；每次新编程重新取 guard 并检查状态，防止 terminate 后再 issue。

S2MM armed 的原始寄存器要求如下，均在 TX 尚未提交时取得：

| 读取 | 必需条件 |
|---|---|
| S2MM_CR `DMA+0x30` | RS bit0=1，RESET bit2=0，IOC/ERR IRQ enable 存在 |
| S2MM_SR `DMA+0x34` | HALTED bit0=0，IDLE bit1=0，SGIncld bit3=0，无 DMA/SG error |
| S2MM address `DMA+0x48` | 等于本次 RX DMA address+8 |
| S2MM_LENGTH `DMA+0x58` | 等于本次 RX capacity 40/48，而不是输出有效长度 |

这些只读观察建立在固定 provider 同步启动路径和已验证 DMA 配置之上。探针不能写 DMA CR/SR/地址/LENGTH，不能通过 `/dev/mem` 或第二驱动编程 DMA。

三方完成后、任何 terminate/reset/下一次 BTT 之前，必须核对：TX/RX 均收到非空 `callback_result` 且为 `DMA_TRANS_NOERROR`；两 cookie 均 `DMA_COMPLETE`；两方向 `IDLE=1, HALTED=0, SGIncld=0` 且无硬件错误；S2MM_LENGTH=8/13；M6 ACTIVE_TAG 匹配、STATUS=2、ERROR_CODE=0、IN_BYTES_ACCEPTED=16/21、OUT_BYTES_ACCEPTED=8/13，且匹配 PL IRQ 已观察。再执行 DMA 读屏障及 byte/guard 检查。Simple provider residue 固定零，不是长度证据。

## 8. 取消、provider 双向停止与恢复

NO_TX_TIMEOUT 已 arm RX 并接受 M6 START，但没有任何 MM2S descriptor。期限前若出现正常 RX 完成、M6 DONE 或输出 bytes 非零，用例失败。期限到达只改变恢复状态，不授予内存读取或释放权。

所有中途失败、期限、取消和最终收尾采用同一个门：

1. 在短 config guard 内进入 RECOVERING，禁止所有新编程，保存已触及的两通道/descriptor。释放锁，保存 M6/DMA 原始状态和当前身份；屏蔽 M6 IRQ_ENABLE，发送 COMMAND=ABORT。不能先无限等待 M6 quiescent。
2. 在可睡眠且不是 callback/ISR 的上下文先后对 MM2S、S2MM 调用 `dmaengine_terminate_sync()`，记录两个返回值。即使只 issue RX，也对已取得的两方向处理，因为该 AXI DMA reset 影响整个核。
3. 读取两个方向 CR/SR，要求两者均 `RS=0, RESET=0, HALTED=1`；确认 stop 读回未超期、DMA callback 同步已结束。HALTED 时不要求 IDLE=1。terminate 返回 0 或某一方向停机均不足。
4. 在 NO_TX_TIMEOUT 场景保存 M6 ABORTED 结果（STATUS=8、ERROR_CODE=0，byte counts=0），确认没有意外 RX callback；然后执行第 3 节 GPIO local reset。其它错误/背压场景不要求 soft cancel 一定先达到 quiescent，DMA 停止成立后可用该共同 local reset 清理保留 beat/内部状态。
5. 局部 reset 释放并验证 M6 reset 初态后，同步 M6 IRQ，退出/封闭旧事件对象。只有此时才检查 timeout 的整块 RX 仍为 poison，登记旧任务输出无效及 buffer 可复用。
6. 两次 terminate 后释放两条 DMA 通道并从同一 consumer 重新 request 两条，核对新的 DMA device 与原 allocation device 相同，并复核两方向 IOC/ERR IRQ enable 和初始 halted 状态；不改用其它 provider。新 epoch/tag 运行 RETRY。

provider 的 `xilinx_dma_terminate_all()` 会调用 stop/reset，但 reset/stop 失败不保证以返回值传播；`xilinx_dma_synchronize()` 通过 tasklet 同步。任一方向 reset 会影响另一方向硬件，且资源申请只恢复本方向中断，因此必须双向停止读回并重新申请双通道。该结论来自上述固定 hash 的审查和已有回环板测；不能扩展为所有 DMAEngine provider 的通用行为。

RETRY 必须再次满足完整三方完成、byte/guard 和身份规则。最终成功也必须双向 terminate/synchronize、证明停机、清理本地上下文并同步 M6 IRQ，然后才释放 coherent allocations、通道、IRQ/MMIO/设备引用及模块 pin。已有正常 bytes 不足以绕过最终停止门。

## 9. 不能证明停机时的隔离

任一已触及 DMA 的路径无法证明安全停止，进入 QUARANTINE：禁止下一用例、输出无效、`buffers_reusable=false`，保留 coherent allocations、通道、callback/IRQ 对象、设备引用、MMIO 和模块 self-reference；不调用 dma_free_coherent、不 release channel、不让失败的 init 自动卸载回调代码。隔离内存单列，不能计入“释放成功”。

如果 provider terminate/synchronize 本身不返回，测试保持未完成，runner 的观测超时不能强杀内核执行或撤销引用。有限探针不以此宣称完成生产独立恢复监督；阻塞调用仍保有引用，后续由独立板级恢复取得停写证据。

runner 遇到 FAIL/QUARANTINE、缺失结果或未完成时不得卸载模块、删除 overlay、重编程 FPGA 或强制回收。局部 reset 只证明本地旧流不再出现，不证明 DDR 停写；软件不能用 GPIO feedback 绕过第 8 节 DMA 门槛。

## 10. 证据协议、退出与后续范围

每次 run 用新的 `reports/P3-004/<run_id>/`，保存完整内核日志、构建/加载记录、profile/生成产物/固件/overlay/模块 hash、实际 kernel/provider/板卡身份、物理映射、IRQ 编号及 `/proc/interrupts` 前后快照。原始 trace 需含：

- FIXTURE/M6 身份，GPIO assert/release feedback 和 M6 reset 读回。
- 每 work 的 epoch/tag、RX armed CR/SR/address/BTT、START 配置与 ACTIVE_TAG/STATUS 见证；首个 MM2S issue 必须晚于上述两证据。
- TX/RX/PL 独立事件与身份、原始 callback_result/cookie/IRQ 快照、实际顺序和各阶段单调时间；partial event mask 不完成。
- 完成前 S2MM_LENGTH 与 M6 counts/STATUS/ERROR_CODE、全块字节与 guard 结果。
- 超时绝对 deadline、MM2S 未 issue 见证、ABORT、双向 terminate 返回值/停止读回、local reset、重新申请通道与恢复首包。
- 最终停止、引用/内存账本和卸载结果；隔离则记录保留对象，绝不打印 PASS。

结果前缀固定为 `ASR_P3004_M6 <run_id>`，原始寄存器和辅助诊断使用 `ASR_P3004_M6_TRACE <run_id>`。一次成功 run 必须恰有以下六条结果，各一次、严格按此顺序：

```text
ASR_P3004_M6 <run_id> FULL in=16 out=8 actual=8 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1
ASR_P3004_M6 <run_id> TAIL in=21 out=13 actual=13 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1
ASR_P3004_M6 <run_id> TIMEOUT armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 guards=1 pass=1
ASR_P3004_M6 <run_id> RETRY in=21 out=13 actual=13 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1
ASR_P3004_M6 <run_id> FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1
ASR_P3004_M6 <run_id> PASS
```

`pl=1` 包含匹配的实际 M6 IRQ；`guards=1` 包含整块 payload/guard 校验，TIMEOUT 则是整块 RX poison；`local_reset=1` 包含 GPIO asserted/released feedback 及释放后 M6 reset 读回；`buffers_freed=1` 只在双向停机、callback/IRQ 已同步且 coherent allocations 实际释放后成立。所有非正常事件、地址、原始计数、epoch、tag、时间与内存账本写 TRACE，不增加另一种“成功”行。

runner 拒绝缺失、重复、乱序、额外、错字段/长度或异 run_id 冒用的结果。result 初值为进行中，只有全部用例、FINAL_STOP 和安全释放完成才设为 0 并输出 PASS；FAIL/QUARANTINE 不能伴随本 run 的 PASS。runner 同时核对 result 与完整有序结果，不以 insmod 返回或旧日志判断通过；失败/未知结果不能触发卸载或其它自动清理。

| 本轮验收子项 | Requirements / S ID | 证据与边界 |
|---|---|---|
| RX/START/TX 顺序及前缀数据 | M00-TM-002/003、M05-TM-001/002/006、M06-TM-201；M5.S01/S03/S05、M6.S01～S04/S06 | 实际 armed、接受见证、TX/RX/PL 和字节/长度一致；不验证模型数学 |
| M6 IRQ、三方归约 | M05-TM-007、M06-ERR-001/003；M5.S06、M6.S04/S05 | 独立 IRQ 及两个 DMA callback，partial 不成功；全部事件排列另以可控测试证明 |
| 无 TX 超时与恢复首包 | M00-ERR-001、M05-TM-008、M05-ERR-002；M5.S07、M6.S04 | DMA 停止+callback 排空+local reset；有限 RX-only 场景，不冒充在途输出背压板测 |
| stub 取消保持 | M00-TM-006/007、M06-TM-006/007 | RTL 中单独注入 stalled output/cancel，验证外部 beat 不撤回；自然板测未触发则保留 NOT_RUN |

P3-004 的生产 executor/async jobs、完整固定投影工作表、close/remove 竞争、晚到 callback/IRQ、全排列、在途输出背压取消、provider 永久阻塞独立监督、音频并发和持续压力仍需各自证据。本有限联合探针通过不自动完成 P3-004、M5.S05～S07、T-DMA-04、T-INTEG-01 或 G2。
