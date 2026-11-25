# P3-004 领航者 M6 与 Simple DMA 联合验收

2026-11-24 · XC7Z020 · ARM32 Linux `6.12.40-xilinx-g31626ef92ff1` · **联合探针 PASS** · `deployable=false`

完整交付包从干净的 SD 启动环境经 COM3 上传。目标机核对包与文件哈希，通过 FPGA Manager 加载固件，再应用临时设备树并绑定 `xilinx-vdma`。板端脚本独立核对了六条结果记录与对应的寄存器、回调和中断轨迹，返回 0，正常卸载模块。[联合探针合同](../../../docs/spec/implementation/M5_P3_004_M6_JOINT_PROBE.md) · [最终板测](raw/JOINT20261124FINAL-target.log) · [加载记录](raw/JOINT20261124FINAL-provider.log)

| 用例 | 实板证据 |
|---|---|
| FULL | RX armed 读回、M6 START 接受、随后 MM2S issue。实际接收 8 B，TX/RX 回调及 M6 DONE IRQ 同时满足，数据和保护区通过。 |
| TAIL | 21 B 输入、13 B 尾包输出。S2MM 配置容量 48 B，实际长度读回 13 B。逐字节检查和保护区通过。 |
| TIMEOUT | 缺失 TX，RX armed 且 START 已接受。执行 ABORT，读回双通道 `HALTED=1`、`RS=0`、`RESET=0`，RX 保持初值。GPIO 反馈确认本地复位，M6 寄存器回到初态。 |
| RETRY | 同一 provider 重新取得两通道，确认 IOC/ERR 中断使能。以新 epoch 和 tag 重发 21→13 B 尾包，三方完成、长度和数据通过。 |
| FINAL_STOP | 双向停机、同步 DMA 回调与 M6 IRQ，完成本地复位并释放 coherent 内存。运行器确认模块已卸载，板卡随后重启。 |

本次三个成功 work 的实际事件顺序均为 PL→TX→RX。DMA 回调有独立 cookie，M6 IRQ 有匹配的 tag、状态和字节计数。50 ms 是诊断用等待配置，受 jiffies 粒度和串口日志影响，生产期限与性能指标继续保留 TBD。[最终轨迹](raw/JOINT20261124FINAL-target.log)

独立 Icarus 用例覆盖 stub 的完整包、尾包、背压、取消、坏帧和复位，以及 wrapper 的物理 AXI-Lite 地址、防别名、IRQ 和复位反馈。Vivado 2025.2 实现后 100 MHz 测试时钟的 WNS 为 +0.273 ns、WHS 为 +0.021 ns，路由错误为 0。Vivado 在成功写出 bitstream 后以 `EXCEPTION_ACCESS_VIOLATION` 退出。已记录退出码，并通过 Bootgen 转换和板上运行验证了该产物。四条 BD 严重警告来自对输出接口只读属性的写入尝试，生成接口和实板验证确认了 64-bit TDATA、TKEEP、TLAST 和 TREADY。目标内核模块以 `W=1` 完成 ARM32 交叉构建。设备树已与启动 FIT 的系统 DTB 测试合并。[RTL 复跑数据](raw/rtl-referee-results.json) · [时序](raw/implemented_timing.rpt) · [路由](raw/route_status.rpt) · [实现日志](raw/hw4-vivado.log) · [Kbuild](raw/m6-joint-v4-kbuild.log) · [设备树](raw/layout-validation.log)

首轮板测中内核探针报告了完整的成功与停机记录。板端校验脚本因混合 CRLF 报错并保留已加载模块。独立确认模块 result、引用计数和 FINAL_STOP 后正常卸载，随后仅将校验脚本转成 LF 并复跑。最终交付包从重启后的干净环境再次读取包内 LF 文件并完成全部用例。独立日志校验负例覆盖缺行、重复、乱序、隔离和错误寄存器记录。[初次运行](raw/JOINT20261124V4-target.log) · [安全卸载记录](raw/JOINT20261124V4-cleanup.log) · [脚本负例](raw/runner-raw-negative.log) · [结果记录负例](raw/runner-markers-negative.log) · [最终重启确认](raw/JOINT20261124FINAL-clean.log)

## 复跑

在干净系统上解包、核对哈希、加载同包 FPGA 固件并应用临时设备树。加速器和 DMA 通道由此探针独占。以下命令在该发布包目录运行，并为每次测试指定唯一 run ID。[测试交付包](../../../artifacts/board/20261124-p3-004-navigator-m6-joint/p3-004-m6-joint.tgz) · [清单](manifest.json)

```sh
set -e
sha256sum -c SHA256SUMS
test ! -e /sys/bus/platform/devices/40400000.dma
mkdir -p /lib/firmware
cp asr-p3004-m6-joint.bin /lib/firmware/asr-p3004-m6-joint.bin
mgr=/sys/class/fpga_manager/fpga0
echo 0 > "$mgr/flags"
echo asr-p3004-m6-joint.bin > "$mgr/firmware"
grep -qx operating "$mgr/state"
conf=/sys/kernel/config/device-tree/overlays
test -d "$conf" || mount -t configfs configfs /sys/kernel/config
ov="$conf/asr-p3004-m6-joint"
mkdir "$ov"
cat navigator-m6-joint-test.dtbo > "$ov/dtbo"
grep -qx applied "$ov/status"
sh run_p3_004_m6_joint_probe.sh ./asr_m6_joint_probe.ko \
    /lib/firmware/asr-p3004-m6-joint.bin \
    7c723f297795abe41db75a01a55db9a3420a387a510cecced33862a90d1b149f joint_replay_01 --run-joint
```

P3-004 后续覆盖全部事件排列、晚到事件、真实 in-flight close/remove、输出组装、启动/停止失败与隔离监督。真实 M7/M8、模型输出和加速性能继续按各自验收任务取证。[开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md#17-当前下一任务与排期方式)
