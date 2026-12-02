# V06-02 连续页内块

起点 7d6a3975e3f58e60b0e0145cdab91792861e4a89。内部 scheduler 接收一对已由 M5 授权的连续区间和字节数，检查 8 B 对齐、非零、不重叠及 33 位 exclusive end。每块按剩余长度、源页剩余、目的页剩余及叶缓冲 128 B 取最小。W0 单在途，内部块只有数据和对应 tag/status 都退休后才能 ACK 并推进；一份外部提交保持一个最终完成。该内部接口尚无用户 MMIO/IRQ 绑定。

复跑：在有 Icarus 的仓库根执行 `scripts/verification/run_matrix_w0_extent.sh`。本次使用保存环境的 activate.sh。独立预期序列来自源 0x1ff8、目的 0x4fe8、总长 288 B：8、16、128、128、8。独立 byte(i)=(13*i+7) mod 256，比较每拍数据、末拍、每个命令地址与长度和退休先后。实际观测每方向 5 CMD、5 STS、288 B，正常作业 103 时钟，其中 11 拍没有任何 CMD/STS/数据握手。分别在两侧页边界拆包。下一作业在第一块退休到下一块发令间取消，拒绝后续 START/ACK，无新增命令。该 RTL 计数使用接口模型，物理 AXI burst 与 HP 吞吐留待对应后续测试。

Windows 交接包含两个 RTL、同一 TB、AXI memory slave include、生成 binding 的 Tcl。对既有 Vivado 2025.2 生成工程的隔离副本运行：

    vivado -mode batch -source scripts/verification/xsim_matrix_w0_extent.tcl -tclargs <copy/matrix_probe.xpr> <matching/matrix_mover.veo>

匹配 VEO SHA-256 为 55700c06fe20a6352b8c6aaac209fe17653091822a00139bcd3bf88275bb684d。ACTUAL_IP 模式由 Tcl 设置，直接连接生产 W0 RTL、实际 IP、TB 的 AXI slave；核验物理 AR/AW 地址与分页、WLAST/strb、每个写字节与最终累计。验收取 exit 0、passed=1、EXTENT_288_DONE 和 REAL_IP_EXTENT_RETIRED 两个独立 marker。云端仅用示意 VEO/占位模块静态展开该分支；Windows 实际结果待回传。SYNTH/ROUTE/BOARD/PERF 均未签收。

V06-03 的 M7 loader 仍需明确独立读流目的、panel/驻留标记与反压/取消；本次内部串行 copy 叶无向 M7 交付的端口。故未以此冻结 M7 seam，未启动 03。整 job IRQ、故障隔离与 BD/M5 联调和实板停写仍待实施或验证。

8bb5521 Windows 实际 IP 联跑：编译与展开成功，100 us timeout，exit 1，passed=0。3000 ns 首条读命令已接收，ARVALID=1、ar_count=0、nr=X、bvalid=X。修复测试存储器全状态同步复位，显式共享 ARREADY 并将声明置于实例连接之前。HOST 用占位端口注入 X 后复位，再驱动首笔 AR：ar_count=1、RVALID=1。各改动的独立因果与实际 IP 完整结果需 Windows 复跑。

修复后 Windows 实测：已核对三文件变更，Vivado/XSim 2025.2 Rev.37 exit 0、passed=1。EXTENT_288_DONE cmds=5/5 sts=5/5 bytes=288/288 cycles_since_start=276 idle=187；REAL_IP_EXTENT_RETIRED AR=7 AW=5 R=288 W=288。解压子目录曾跳过补丁的重复 timeout 属旧输入。只签收实际 IP + 仿真 AXI slave 的该 288 B 链路；不计入板端吞吐。
