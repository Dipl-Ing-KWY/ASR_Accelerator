# P3-002 领航者 staging 板级验证

2026-11-24 · XC7Z020 · `armv7l` · Linux `6.12.40-xilinx-g31626ef92ff1` · M5.S01/S02/S03 · T-DMA-01/02 · `deployable=false`

[Linux staging 合同](../../../docs/spec/implementation/M5_P3_002_LINUX_STAGING.md) · [固定提交合同](../../../docs/spec/implementation/M5_P3_002_FIXED_SUBMIT.md) · [设备树](../../../ps/driver/dts/navigator-staging-test.dtso) · [板测脚本](../../../tests/dma/board/run_p3_002_target.sh)

| 检查 | 实板结果 |
|---|---|
| 初始系统 | COM3 连通。启动卡为 PetaLinux initramfs 镜像。加载 PL 之前 `/proc/meminfo` 报告 CMA 总量 16,384 KiB、空闲 16,120 KiB。[环境与输入校验](raw/staging-prereq.log) |
| ARM32 ABI | 两个 cross-built smoke 以 `--abi-only` 在板上退出 0。测试包逐文件 SHA-256 核对通过。[板端输出](raw/staging-abi-target.log) |
| 首次加载 | 旧 bitstream 经 FPGA Manager 加载成功，状态为 `operating`。写入 DMA overlay 时串口失去响应，未执行板级 smoke。硬件复位后回到正常 SD 启动。[绑定输出](raw/board-bind.log) · [恢复检查](raw/board-clean-preflight.log) |
| 修正后绑定 | `40400000.dma` 绑定 Xilinx AXI DMA provider，staging 驱动取得两个 DMA 通道并创建设备节点。[绑定日志](raw/staging-reset-fixed-bind.log) · [节点与驱动信息](raw/staging-mmap-fixed-target.log) |
| Coherent 分配与映射 | **PASS**。实际验证 TX 清零与读写、私有角色拒绝映射、部分解映射、关闭 fd 后映射继续存活、最后一次解映射后回收、回执复制失败回滚。[实板输出](raw/staging-mmap-fixed-target.log) |
| 固定提交 | **PASS**。`/out` 和 FFN 输出两个固定投影均返回有效 token，检查了错误身份、角色、PARAM、映射占用、pin 和单槽限制。丢弃后快照及三份 Buffer 的计费均恢复基线。测试退出 0，模块成功卸载。[实板输出](raw/staging-mmap-fixed-target.log) |
| 板测后恢复 | **PASS**。板卡重启后直接进入 ttyPS0 root shell，临时 provider 和 staging 模块均已清除。启动卡的新 FIT 和原镜像备份均完成 SHA-256 读回核对。[重启后验证](raw/staging-final-reboot-verify.log) |

排查发现旧 BD 的 `proc_sys_reset` 将 `aux_reset_in` 接常量 0，且 `C_AUX_RESET_HIGH=0`。这会持续请求辅助复位。重建后的 IP 属性显示辅助复位高有效且 FCLK 外部复位低有效。源脚本加入极性检查，防止生成配置偏离该接线。[旧 IP 属性](../../P3-001/20261123-navigator-8x8-dma/raw/ip_properties.txt) · [修正后 IP 属性](raw/reset-fixed-ip-properties.txt) · [BD 构建入口](../../../scripts/build/build_navigator_dma_probe.tcl)

修正版通过布线和 bitstream DRC，报告 WNS +3.357 ns、WHS +0.042 ns。Vivado 在写出 bitstream 并报告成功后退出时发生访问异常。Bootgen 读取产物成功，FPGA Manager 加载及实板绑定均已验证。[时序报告](raw/implemented_timing.rpt) · [Vivado 日志](raw/vivado-reset-fixed-implementation-v3.log) · [交付包校验](../../../artifacts/board/20261124-p3-002-staging-reset-fix/SHA256SUMS)

第二轮板测区分了测试脚本与驱动问题。脚本改用平台设备的设备树 `reg` 属性核对地址，并使用本机 BusyBox 支持的 `od -b`。独立执行两个 smoke 又复现真实驱动缺陷。Linux 6.12 为新 VMA 预置空 `vm_ops`，旧驱动将它误判为 DMA 后端回调。驱动改为比较 `dma_mmap_coherent()` 调用前后的 `vm_ops` 与 `vm_private_data`。修正版通过目标内核 Kbuild `W=1`、MODPOST 和同一批 smoke。[脚本首次失败](raw/staging-reset-fixed-target.log) · [驱动失败复现](raw/staging-reset-fixed-target-direct-2.log) · [驱动构建日志](raw/staging-mmap-fixed-build-final.log)

运行命令和输入哈希见[运行清单](manifest.json)。复跑时选择最终板测包 `p3-002-board-mmap-fix.tar.gz`，先核对包内 `SHA256SUMS`，再通过 FPGA Manager 加载包内 `.bit.bin`、应用同包 DT overlay，并运行 `run_p3_002_target.sh`。并发映射与设备移除等组合场景仍待专项验证。DMA 数据回环、RX armed 和 M6 计算控制进入 [P3-004 后续验收](../../../docs/AGENT_DEVELOPMENT_PLAN.md#17-当前下一任务与排期方式)。
