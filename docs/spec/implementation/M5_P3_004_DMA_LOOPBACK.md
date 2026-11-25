# P3-004 Simple AXI DMA 物理回环探针

> v0.1 · 2026-11-24 · M5.S01、M5.S03 及 M5.S05～S07 的传输验证子项 · `deployable=false`

导航：[公共合同](../00_INTERFACE_CONTRACT.md) · [M5 行为规格](../05_SHARED_MEMORY_DMA.md) · [M5 实现](05_SHARED_MEMORY_DMA_IMPL.md) · [P3-002 板级证据](../../../reports/P3-002/20261124-target-staging/summary.md)

本合同定义真实 Xilinx Simple AXI DMA 的 `DDR → MM2S → AXIS 直连 → S2MM → DDR` 探针。它在已验证的 P3-002 回环 bitstream 和设备树上运行，取得 RX armed、实际接收字节数、内存保护区与停止后回收的板级证据。探针使用独立测试模块，不接入固定提交 ioctl、HAL、工作表 executor 或 Custom Op。

P3-003 的 M6 控制实现尚未交付。本轮没有 M6 START/DONE、tag、M7 有效字节计数或三方完成，不能据此关闭完整 P3-004、T-DMA-04、T-INTEG-01 或 G2。后续 M6 集成继续遵守公共合同的 `S2MM armed → M6 START 接受 → MM2S` 顺序及三方完成要求。

## 1. 配置、来源与可写范围

| 项目 | 本轮值 / 状态 |
|---|---|
| 板卡与内核 | 领航者 XC7Z020，ARM32 `armv7l`，`6.12.40-xilinx-g31626ef92ff1`；已部署基线 |
| provider | 内核 `xilinx-vdma` 驱动，OF compatible `xlnx,axi-dma-1.00.a` |
| DMA 资源 | `0x40400000`，长度 `0x10000`；MM2S 通道 0，S2MM 通道 1 |
| 传输参数 | Simple / Direct Register，地址 32 bit，AXIS 64 bit，DRE 关闭，BTT 宽度 16 bit；来自已核验配置 |
| consumer | P3-002 的 `asr,navigator-staging-v1`，`dma-names = "mm2s", "s2mm"`，两项 dmas 指向上述同一 provider |
| 测试模块 | `ps/driver/asr_dma_loopback.c`，输出 `asr_dma_loopback.ko`；独立测试入口 |
| 构建入口 | `scripts/build/build_p3_004_dma_loopback.sh`；输出进入新的 `build/` 子目录 |
| 板测入口 | `tests/dma/board/run_p3_004_dma_loopback.sh`；本轮显式 opt-in |
| 生产接口 | `ps/include/asr_uapi.h`、`asr_staging` 的 ioctl、HAL 与固定提交语义均不在本轮修改范围 |
| 探针适用性 | 仅本文固定 provider/内核/IP 组合；不是通用 DMAEngine client 的 armed 或长度 API |
| 生产期限、M6 联合完成、故障压力 | TBD，继续由 P3-003/004/006 及后续集成取证 |

固定板级输入位于 `artifacts/board/20261124-p3-002-staging-reset-fix/`。从其 `p3-002-board-mmap-fix.tar.gz` 读取固件和 overlay，不重新构建另一套同名硬件身份。

| 输入 | SHA-256 |
|---|---|
| `navigator_dma_loopback.bit` | `4116cc5ccd93906925f749b66339590862b94de9732bd34530cc0aceebd0db2e` |
| `p3-002-board-mmap-fix.tar.gz` | `513efc180ba5462416bdae439b6b3f8c3317184c98e800a9bc9a26223b50b503` |
| 包内 `navigator_dma_loopback.bit.bin` | `3d60751b1e50838a014a28bf1dcbe478db16ad5e04bdf02ba3ff0285b8a316c4` |
| 包内 `navigator-staging-test.dtbo` | `457b7d0235ea7197b641355b356264c88050bbe4e81ac055b1e5c4db676fe64c` |

FPGA Manager 的 `operating` 状态只证明设备处于工作状态；磁盘上的固件 hash 只证明文件身份。板测报告须保存本次加载该 hash 固件与应用对应 overlay 的执行记录，并保证加载后到探针结束没有重编程或替换 overlay。探针现有硬件没有可读 build-ID，不能声称单凭软件文件校验完成了硬件身份远程证明。

## 2. 目标 provider 的审查结论

内核源码位于构建 VM 的 `~/navigator-sd-firstboot-r2/navigator-linux/build/tmp/work-shared/zynq-generic-7z020/kernel-source`。审查固定 commit 为 `31626ef92ff11f9d3dee01926720572666fcc65a`，`drivers/dma/xilinx/xilinx_dma.c` 的 SHA-256 为 `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。本地审查副本 `build/board/p3_001_boot_image_audit/xilinx_dma.c` 与该 hash 一致。构建入口须拒绝其它 provider 源文件 hash；构建输出同时记录配置、Module.symvers、编译器及 vermagic。

下表行号对应上述 hash 的源码。provider 升级后须重审这些条件。

| 源码位置 | 已核实行为 | 探针必须采取的措施 |
|---|---|---|
| `xilinx_dma_issue_pending`，1683；`xilinx_dma_start_transfer`，1536 | issue 在 provider 锁内同步调用启动；Simple 路径先 RUNSTOP / 等 HALTED 清除，再写地址与 BTT | issue 返回之后读回接收地址、BTT 和状态；返回本身不是 armed 证明 |
| `xilinx_dma_tx_status`，1269 | cookie 状态与 residue 分开；Simple residue 固定为零 | residue=0 不能作为传满或长度相等证据 |
| `xilinx_dma_chan_desc_cleanup`，1047；IRQ handler，1873 | descriptor 的错误经 `callback_result` 返回；IRQ 路径可能先处理硬件错误位 | 使用 `callback_result`，要求非空结果且 `DMA_TRANS_NOERROR`，并另查 cookie 和寄存器 |
| `xilinx_dma_terminate_all`，2485 | stop/reset 失败可写日志，但函数最终返回 0；内部 reset 结果未传播 | 同步终止返回值与双向停机读回共同作为释放门槛 |
| `xilinx_dma_synchronize`，2521 | 等待该通道 tasklet 退出 | 只能在可睡眠的非回调上下文调用；资源和回调对象保留至同步结束 |
| `xilinx_dma_alloc_chan_resources`，1218；`xilinx_dma_chan_reset`，1780 附近 | AXI DMA reset 影响两方向；资源申请给当前方向重新使能中断 | 双向终止后重新获取两条通道，并核对 DMA device 与两方向中断使能，再测恢复后首包 |

Linux 通用 API 规定申请的通道具有独占性，描述符 submit 与 issue 是不同阶段，同步终止不得在回调中执行。本文的寄存器读回在这些通用 API 之上限定到已审查 provider。[DMAEngine client API](https://docs.kernel.org/driver-api/dmaengine/client.html)

AMD PG021 定义：Direct Register 模式的 S2MM_LENGTH 在完成后更新为实际写入 AXI4 接口的字节数；HALTED 表示 DMA 操作已停止；任一方向软复位影响整个 AXI DMA 核。本轮将这些硬件条件与 provider 行为一起验证。[S2MM_LENGTH](https://docs.amd.com/r/en-US/pg021_axi_dma/S2MM_LENGTH-S2MM-DMA-Buffer-Length-Register-Offset-58h) · [S2MM_DMASR](https://docs.amd.com/r/en-US/pg021_axi_dma/S2MM_DMASR-S2MM-DMA-Status-Register-Offset-34h) · [MM2S_DMACR](https://docs.amd.com/r/en-US/pg021_axi_dma/MM2S_DMACR-MM2S-DMA-Control-Register-Offset-00h)

## 3. 进入条件与 MMIO 所有权

板测入口要求 root、目标架构与精确内核、正确模块 vermagic、已加载上述固件/overlay、唯一匹配的 provider/consumer。`asr_staging` 必须已经卸载，`/dev/asr-staging` 不存在，consumer 没有绑定其它驱动。两条 DMA 通道都必须经 `dma_request_chan()` 独占获取；任一失败时不启动传输，不扫描或借用其它 DMA。

模块进入条件为 `enable=1` 和新的 `run_id`。`enable` 默认关闭；`run_id` 限 8～32 个 ASCII 字母、数字或下划线。参数加载后不可改写。模块内仍须校验 OF 引用、provider 资源范围、通道方向、64-bit 数据宽度、32-bit 地址、16-bit BTT、Simple/DRE 配置，不能只信任 shell 预检。

TX/RX 的 `dmaengine_get_dma_device()` 必须指向同一非空、匹配的 DMA provider device。coherent 分配与释放使用该设备；显式持有 consumer、DMA device 及必要的 provider 生存期引用。测试期间禁止另行绑定 staging、移除 provider/overlay 或重编程 FPGA。

DMAEngine provider 仍是唯一 DMA MMIO 写者。探针可在核对 OF resource 后，对该范围建立只读用途的 `ioremap`，只使用 `readl` 观察以下寄存器。它不申请第二份寄存器控制权，不调用 `writel`、不清 IRQ、不通过 `/dev/mem` 或用户程序写 DMA 寄存器。

| 寄存器 | MM2S offset | S2MM offset | 本轮用途 |
|---|---:|---:|---|
| DMACR | `0x00` | `0x30` | RS bit 0、RESET bit 2、IOC/ERR interrupt enable |
| DMASR | `0x04` | `0x34` | HALTED bit 0、IDLE bit 1、SGIncld bit 3、DMA/SG error 状态 |
| 地址 | `0x18` | `0x48` | S2MM 目的地址与已提交 DMA 地址相等 |
| LENGTH / BTT | `0x28` | `0x58` | 启动前容量与完成后实际接收字节数 |

首次提交前，两方向必须 `RS=0, RESET=0, HALTED=1, SGIncld=0` 且无硬件错误，中断使能满足 callback 要求。不对未知运行状态先执行 reset 再假定身份正确。恢复重新申请通道后重做相同检查。HALTED 时 IDLE 不要求为 1；PG021 明确该情况下 IDLE 为 0。

## 4. 固定用例与内存布局

成功用例顺序为 8、13、256、4096 字节，接着执行一次 RX-only 超时，再执行恢复后的 256 字节。全部地址按 8 字节对齐，DMA 起点为 coherent allocation 的 `+8`，验证非零 offset。13 字节覆盖末个 AXIS beat 的部分有效字节；本轮通过内存内容和硬件实际长度取证，不声称观测了逐拍 TKEEP 波形。

RX 提交容量固定为 `ALIGN(payload_bytes + 32, 8)`，大于预期 packet。TX 长度恰为 payload_bytes。各长度为：

| 用例 | TX bytes | RX capacity | 验收 actual bytes |
|---|---:|---:|---:|
| CASE 8 | 8 | 40 | 8 |
| CASE 13 | 13 | 48 | 13 |
| CASE 256 | 256 | 288 | 256 |
| CASE 4096 | 4096 | 4128 | 4096 |
| TIMEOUT | 不提交 TX | 288 | 不作完成长度解释；停止后整块 RX 保持 poison |
| RETRY | 256 | 288 | 256 |

两块独立 coherent allocation 至少各有 `8 + 4096 + 32 + 32 = 4168` 字节，包含 8 字节 prefix、最大 RX 可写容量和至少 32 字节末端 guard。CPU 在提交前把两块完整 allocation 初始化为 `0xa5`；仅 TX `[8, 8+payload_bytes)` 填入确定性 pattern。

基准 pattern 为 `pattern(i) = ((i * 37 + 19) XOR (i >> 3)) AND 255`，i 从 payload 的 0 开始。若加入 case tag 使恢复用例与前次 256 字节不同，必须在本合同和 TRACE 中固定该规则，独立测试按同一公式推导。摘要或 CRC 可作为诊断，不能替代逐字节对比。

成功验收检查整个 allocation：TX payload 与原 pattern 一致，TX 其它字节保持 `0xa5`；RX payload 与 pattern 一致，RX prefix、`[payload_bytes, RX capacity)` 的尾区及 capacity 之后的 guard 全部保持 `0xa5`。该检查发现已分配范围内的意外写入，不替代 DMA 地址范围审查，也不声称检测了任意地址的全部越界写。

所有 `offset+length`、capacity、allocation 大小和 DMA 末地址先检查溢出及 32-bit 地址域。任何零长度、超容量或不对齐地址在 issue 前拒绝。该探针不以故意错误地址、短于 packet 的 RX buffer 或越界写入制造故障。

## 5. RX armed 与正常完成

每用例只允许一对描述符在途。提交前初始化 callback 对象、结果、completion、cookie 记录及内存；callback 可在 issue 返回前执行。TX 发布前使用适当的 DMA 写屏障。RX 尚由设备拥有时 CPU 不检查 payload。

执行顺序如下：

1. 申请并填好 TX/RX，保存本用例身份和预期长度。coherent allocation、callback 对象与模块代码取得覆盖完整异步生命周期的引用。
2. 准备并提交 `DMA_DEV_TO_MEM` 的 S2MM 描述符，安装 `callback_result`，检查 cookie，再调用 issue。
3. TX 尚未提交/issue 时，通过 `readl` 获取 S2MM CR/SR、目的地址、LENGTH。要求 `RS=1, RESET=0, HALTED=0, IDLE=0, SGIncld=0`，无 DMA/SG error，地址为 `rxdma+8`，BTT 为本次 RX capacity。记录原始值及预期值。
4. 这些条件成立后才准备/提交/issue `DMA_MEM_TO_DEV` 的 MM2S。缺少条件直接进入停止路径，不能等待固定 sleep 后绕过 armed 检查。
5. 等待两方向 callback，并检查结果、cookie 和寄存器。callback 只保存提供者返回结果并唤醒，不终止 DMA、不释放资源、不进行下一次提交。
6. 读取 S2MM_LENGTH；该读必须早于任何 terminate/reset、下一次 RX BTT 写或通道释放。通过完成和长度检查后用必要的 DMA 读屏障，再逐字节检查整块内存。
7. 正常用例之间不 reset。对固定 provider 的 tasklet 执行同步，确认旧 callback 已退出，再复用 callback 对象和缓冲。下一用例重新初始化状态、填充内容与 arm RX。

第 3 步的 armed 证明来自“该 provider 同步执行地址/BTT 写”与“硬件状态、地址、容量的读回”组合，仅适用于本合同身份。通用 `issue_pending()` 的返回、descriptor 非空或 `DMA_IN_PROGRESS` 均不能单独代替此证据。

正常完成必须同时满足：

- TX/RX 各收到正确对象的非空 `callback_result`，结果均为 `DMA_TRANS_NOERROR`，对应 cookie 均为 `DMA_COMPLETE`。
- 两方向 `IDLE=1`、`HALTED=0`、`SGIncld=0`，没有 DMA/SG 错误；不能只依 cookie 或 IRQ 数量判成功。
- S2MM_LENGTH 精确等于 payload_bytes；不能用提交容量减 Simple residue 得到“实际长度”。
- 整个 TX/RX allocation 的 payload、prefix、尾区和末端 guard 全部正确；`guards=1` 表示这组完整逐字节检查通过。

回调返回的 residue 仅可记录为 provider 诊断。provider 会在 Simple 模式把它置零，与接收 8 字节还是 40 字节没有对应关系。该板级长度证据也不取代后续 M6/M7 的有效字节计数、packet/TLAST 校验和三方完成。

正常用例每方向 callback 等待上限为 2000 ms，RX-only 用例等待 50 ms，停止读回等待上限为 1000 ms。这些是有限探针的保守试验参数，不是生产 job/work 性能期限；报告记录实际时间，生产 deadline 仍按 M05-TM-003/008/201 独立取证。

## 6. 超时、停机与恢复后首包

RX-only 用例只提交并证明 S2MM armed，完全不提交 MM2S，因此直连 AXIS 不应出现新 packet。50 ms 内若出现 RX callback，或停止前观察到意外完成/错误，该用例失败。预期超时不自动授予 Buffer 访问或回收权。

所有运行错误、提交中途失败、预期超时与最终退出均走同一安全门：停止新提交，保存诊断，在可睡眠上下文先后对 TX/RX 调用 `dmaengine_terminate_sync()`，检查返回值，并读回两个方向。只有两个方向均 `RS=0, RESET=0, HALTED=1`、停止读回未超期、callback 同步已结束，才确认停写。只检查一个方向、只看 reset bit 清除或只看 terminate 返回 0 均不足。

安全停机后再检查 RX-only 用例：没有 RX callback；TX 内容未变；整个 RX allocation 保持 `0xa5`。这证明本次没有输出源的等待和停止路径，没有覆盖在途 TX、背压输出、晚到外部 IRQ 或 M6 ABORT 的取消场景。

软复位会清另一个方向的硬件中断使能。两次 terminate 后，不能直接复用通道发恢复用例。安全停机已证明后，释放两条通道并从同一 consumer 重新 request 两条通道；保留 allocation 的 DMA device 引用并核对新通道仍使用该设备。重新确认两方向 IOC/ERR 中断使能、初态和 profile，再运行 RETRY 256。重获失败则保留已完成停机证据并报失败，不改用另一 provider。

最后的 RETRY 完成仍须再次双向终止、同步并证明停机，随后才释放 coherent allocations、通道、映射与设备引用，最终输出 PASS。最终停止不通过时，即使之前所有 bytes 正确，也不能输出 PASS。

## 7. 不可证明停止时的隔离

任何已触及 DMA 的路径若不能证明安全停止，进入 `QUARANTINE`：结果失败，禁止后续用例，保留 coherent allocations、DMA 通道、callback 对象、设备引用、MMIO 映射和模块 self-reference。不调用 `dma_free_coherent()`、`dma_release_channel()`，不让失败的 init/probe 自动回滚这些资源。所保留内存单列为隔离占用，不能计为已释放。

模块在 issue 前 self-pin，隔离时保持加载并输出不可复用状态，不能返回导致回调代码卸载的 init 错误。正常结束只在全部回调退出和停止证明成立后解除 self-pin。测试 runner 见非零结果、QUARANTINE、缺失证据或未知结果时不卸载模块，不强制清理、不删除 overlay、不重编程。后续处理须通过单独的板级恢复操作取得停写证据。

如果 provider 调用或同步本身不返回，运行保持未完成，已有引用不得释放。runner 的用户等待超时只提供观测边界，不是强杀内核操作或回收的证明。本轮不以这个有限探针声明满足生产 M05-ERR-201 的独立恢复监督；永久阻塞注入、晚到 callback、close/remove 竞争继续待验。

## 8. 参数、日志与复跑入口

模块参数为 `enable=1`、`run_id=<id>`，只读 `result` 的初值是 `-EINPROGRESS`（`-115`），成功为 0，失败为负 errno。`insmod` 成功只表示模块仍可观察，不等于 DMA 测试 PASS。runner 必须检查 result 和本次唯一 run_id 的完整有序结果。

结果协议仅使用 `ASR_P3004 <run_id>` 前缀；成功必须恰有以下 7 行、各一次、按此顺序：

```text
ASR_P3004 <run_id> CASE bytes=8 actual=8 armed=1 tx=1 rx=1 guards=1 pass=1
ASR_P3004 <run_id> CASE bytes=13 actual=13 armed=1 tx=1 rx=1 guards=1 pass=1
ASR_P3004 <run_id> CASE bytes=256 actual=256 armed=1 tx=1 rx=1 guards=1 pass=1
ASR_P3004 <run_id> CASE bytes=4096 actual=4096 armed=1 tx=1 rx=1 guards=1 pass=1
ASR_P3004 <run_id> TIMEOUT rx_armed=1 tx_issued=0 halted=1 pass=1
ASR_P3004 <run_id> RETRY bytes=256 actual=256 armed=1 tx=1 rx=1 guards=1 pass=1
ASR_P3004 <run_id> PASS
```

原始寄存器与辅助诊断使用独立前缀 `ASR_P3004_TRACE <run_id>`，不占用上述 7 行。ARM 至少保留 CR/SR、实际地址/BTT、预期地址/BTT；COMPLETE 保留双向 SR 与实际长度；STOP 保留双向 CR/SR 及 terminate 返回值；恢复记录保留重新申请通道和中断使能检查。所有原始寄存器都在 reset 之前保存相关完成/错误快照。

runner 应拒绝缺失、重复、乱序、额外、其它 run_id 冒用或含 FAIL/SKIP/QUARANTINE 的结果。只有 result=0、7 条结果完全匹配且无隔离时，才执行普通模块卸载，并记录卸载结果。保留原始 kernel log 和相同快照提取的 TRACE，不用旧 run 的 PASS 补齐本次缺失行。

构建使用已准备的目标内核配置和符号表，给每次构建新的输出目录：

```bash
CROSS_COMPILE=<ARM32-prefix> bash scripts/build/build_p3_004_dma_loopback.sh \
  <kernel-source> <kernel-output> <new-build-output>
```

在固件与 overlay 已通过本次部署记录核验、staging 已卸载的目标板上：

```sh
sh run_p3_004_dma_loopback.sh ./asr_dma_loopback.ko p3004_20261124_01 --run-dma
```

该入口不负责刷写启动介质、修改 boot 或自动选择 bitstream。板级操作与日志采集由集成任务执行；本合同和离线验证不使用串口或改变板上状态。

## 9. 验收与追踪

| Test 子项 | Requirement / S ID | 预期与证据 |
|---|---|---|
| T-DMA-01 / profile 拒绝 | M00-FR-002、M00-IF-012、M05-FR-001；M5.S01 | 错 kernel/provider/DT、未 opt-in、忙通道在 issue 前拒绝；无生产 UAPI 改动 |
| T-DMA-01 / 4 个物理回环 | M05-IF-001、M05-TM-001/002/006；M5.S01/S03、S05 传输子项 | 实板 armed TRACE、两方向成功 callback/cookie、实际长度、整块 byte/guard 检查 |
| T-DMA-02 / RX-only 超时 | M00-ERR-001、M05-ERR-002；M5.S01、S07 停止子项 | 没有 TX issue；超时后双向停止/同步，RX 全 poison、TX 不变 |
| T-DMA-02 / 恢复后首包与最终回收 | M05-TM-009、M05-ERR-002；M5.S03、S07 | 同 provider 重新获取、两方向 IRQ 可用、256 字节正确、最后停机证明及普通 unload |
| 隔离逻辑审查 / 可控替身 | M05-ERR-002/201；M5.S07 | 停机读回失败禁止 release/free/unpin；替身结果单列，不冒充实板 reset 失败 |
| 日志验收器负例 | T-DMA-01/02 证据完整性 | 缺行、重复、乱序、错误 actual、失败/隔离、非零 result 均拒绝；伪造日志单测不计为板测 |

每次交付在新的 `reports/P3-004/<run_id>/` 保存源码/规格/脚本 hash、provider 源码 hash、内核配置与工具环境、输入固件/overlay hash、完整命令、退出码、原始日志及解析结果。报告注明 `deployable=false`，将 host 检查、目标构建、真实 DMA 板测与未运行项目分开。

本轮允许的板级结论是“固定身份的 Simple DMA transport 子项 PASS”。生产 work executor、M6 START/DONE/ERROR、三方完成所有排列、独立 deadline、在途取消、晚到 IRQ、close/remove、真实 reset 失败与持续压力仍按原 P3-004/006 计划验收。
