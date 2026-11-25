# P3-001 领航者 8×8 DMA 配置核对

2026-11-23 · M5.S01 与 PL 集成 · T-ARCH-01 离线配置子项 · `deployable=false`

> 2026-11-24 板测发现此批回环 bitstream 的辅助复位极性错误。领航者板测使用已验证绑定的修正版和对应设备树，见 [P3-002 板测与交付包](../../P3-002/20261124-target-staging/summary.md)。

在曾用于首启镜像的领航者 PS BD 副本上加入 AXI DMA 7.1 回环探针。它用于验证 8×8 双投影所需的传输配置，数据路径在 AXIS 上从 MM2S 直接回到 S2MM。供数、计算和结果重组继续由 M7/M8 集成任务验证。[首启镜像输入](../../P1-003/20261121-navigator-petalinux/summary.md) · [8×8 选型](../../P4-001/20261123-m8-array-sizing/summary.md)

| 配置 | 候选值与证据 |
|---|---|
| 器件与工具 | `xc7z020clg400-2`，Vivado/SDTGen 2025.2 |
| 控制和 DDR | PS GP0 → AXI DMA AXI-Lite，地址 `0x40400000`、64 KiB 窗。两个 DMA master → HP0，BD 地址窗为 0 至 1 GiB |
| 数据面 | MM2S 和 S2MM 均为 64 位 AXIS 和 64 位 AXI memory map，32 位地址。HP0 使用非硬件一致性路径，由 Linux DMA API 管理可见性 |
| 模式与容量 | Simple，SG/DRE/Micro DMA 关闭。地址按 8 B 对齐，BTT 16 位，单方向长度上限 65,535 B |
| IRQ | F2P 位 0 为 MM2S、位 1 为 S2MM。SDT 的 GIC SPI 号为 29、30，转换后的 GIC INTID 为 61、62 |
| 时钟与复位 | 以 FCLK0 100 MHz 驱动 GP、HP、DMA 与互连。FCLK_RESET0_N 经同步复位模块分发。AXI DMA 复位涉及自身两方向 |
| 音频与 M6 | 探针占用加速器路径，后续预留独立 Audio DMA 和本地 M6 IRQ/复位，实际分配待集成 |

Vivado BD 校验、XSA 与 SDT 生成已执行，设备树经 CPP 展开和 DTC 编译。Vivado 生成的 HP0 适配对 ARID/AWID/WID 高位补零，低位用于当前两路 DMA master 的区分。SDT 生成的节点名触发 DTC 的 unit-address 风格告警。两类原始诊断保留在日志中。[硬件规格](https://docs.amd.com/r/en-US/pg021_axi_dma/Field-Descriptions) · [PS/PL 中断](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Interrupt-Signals)

回环探针已通过 Vivado 布局布线并生成 bitstream，100 MHz 下实现后 setup WNS 为 +2.791 ns。XSA 内嵌 bitstream 与单独导出的文件逐字节一致，HWH 和 SDT 的配置核对通过。DMA IP 综合子日志记录一次目录创建报错，后续综合、布局布线、bitgen 和 XSA 导出均实际完成。实板加载、PetaLinux 平台设备绑定和回环传输均待执行。[时序](raw/implemented_timing.rpt) · [构建证据](manifest.json) · [回环 bitstream](../../../artifacts/bitstreams/20261123-navigator-dma-loopback/navigator_dma_loopback.bit)

## 当前镜像与 provider

从现有 `image.ub` 中取出并核对 FIT 内核和设备树的哈希。内核内嵌配置为 `CONFIG_XILINX_DMA=y`、`CONFIG_DMA_ENGINE=y`、`CONFIG_DMA_CMA=y`、默认 `CONFIG_CMA_SIZE_MBYTES=16`。原镜像的设备树只有 PS DMA，缺少候选 AXI DMA 节点。Kconfig 中的 CMA 值是镜像默认配置，内核运行时可用连续内存、实际分配和压力下的碎片情况均待测。[FIT 核验](raw/boot_image_identity.json) · [候选 SDT](raw/pl.dtsi)

内核标识 `6.12.40-xilinx-g31626ef92ff1` 与 AMD 源码 revision `31626ef92ff11f9d3dee01926720572666fcc65a` 对应。该 provider 从设备树读取长度位宽和地址宽度，Simple 启动路径写入首个 segment 的地址和 BTT。因此本候选约束每方向仅提交一个连续、对齐且不超过 BTT 的 span，并串行处理一个 work。

有三个实板验收条件直接影响 M5。通用 `issue_pending()` 无法证明 RX 已 armed，须记录目标寄存器/握手证据。Simple 路径无可靠 residue，完成时用受控长度证据及字节对照。该源码的 terminate 路径即使记录 stop 失败仍可返回 0，故取消后须额外见证停止写入和回调排空，再释放或重用 buffer。P3-004 的回环须涵盖 38,920 B 全长、错误和取消恢复。[目标 DMA provider 源码](https://github.com/Xilinx/linux-xlnx/blob/31626ef92ff11f9d3dee01926720572666fcc65a/drivers/dma/xilinx/xilinx_dma.c#L2485) · [DMAEngine API](https://docs.kernel.org/driver-api/dmaengine/client.html)

## 与 8×8 的容量交接

离线参考使用 64 B staging slot 对齐，数据 staging 分区设为 4 MiB，每次只接受一个逻辑 job。该预算只覆盖输入 slots、单个 RX Tile 和完整私有输出。驱动元数据、实际分配粒度、音频/ORT 并发内存和在板可用 CMA 由后续测量核对。8×8 的 38,920 B 包已超过 15 位 BTT 的 32,767 B 上限，候选 16 位配置覆盖它。[配置单源](../../../configs/model_preparation/navigator_dma_8x8_reference.json) · [P1-006 工作表与布局](../../P1-006/20261123-navigator-8x8-reference/summary.md)

## 复跑

在项目根目录执行下列命令。PS BD 路径来自已核验的首启工程，也可用项目的 PS XSA 构建脚本在独立目录生成。SDTGen 2025.2 在 Windows 上使用斜线格式的路径。

```powershell
$root = (Get-Location).Path.Replace('\','/')
$reference = Get-Content configs/model_preparation/navigator_dma_8x8_reference.json -Raw | ConvertFrom-Json
$bd = "$root/build/board/navigator_ps_xsa_sd_cd_20261121/project/navigator_ps.srcs/sources_1/bd/navigator_ps/navigator_ps.bd"
$out = "$root/build/board/navigator_dma_probe_replay"
Push-Location "$root/build/board"
try {
    & vivado -mode batch -source "$root/scripts/build/build_navigator_dma_probe.tcl" -tclargs $out $bd $reference.transport.axis_bytes $reference.transport.btt_bits $reference.transport.address_bits ([int]$reference.transport.dre)
    if ($LASTEXITCODE) { throw 'Vivado BD build failed' }
    & sdtgen -xsa "$out/navigator_dma_probe.xsa" -dir "$out/sdt"
    if ($LASTEXITCODE) { throw 'SDTGen failed' }
    Copy-Item "$root/reports/P3-001/20261123-navigator-8x8-dma/raw/implement_probe.tcl" "$out/implement_probe.tcl"
    Push-Location $out
    try {
        & vivado -mode batch -source implement_probe.tcl
        if ($LASTEXITCODE) { throw 'Loopback implementation failed' }
    } finally {
        Pop-Location
    }
} finally {
    Pop-Location
}
```
