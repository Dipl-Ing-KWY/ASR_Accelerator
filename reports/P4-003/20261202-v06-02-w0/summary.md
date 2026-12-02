# V06-02 W0 首个 transport leaf

起点 b055daa。单条页内对齐 8～128 B 诊断搬运，源、目的范围互斥。单读/单写，各自 CMD/STS，读取内容逐拍转存并写回；数据与匹配 status 独立计数。无新 MMIO 暴露，本叶由未来 job 控制器持有。核心仿真使用独立硬编码 CMD 字与两拍已知字节，写端反压，延迟成功状态；检验越页拒绝、错误 tag、取消时保持已置 VALID 的命令和永久隔离。模型层面以命令、流与状态握手作为外部边界。

    . /workspace/asr-cloud-setup/activate.sh
    scripts/verification/run_matrix_w0.sh

已安装 Icarus 的普通环境可直接运行第二条。rtl.log 为实跑输出。正常示例 1 条读命令、1 条写命令、各 2 个 64b 拍，写数据 3 周期反压，末拍后状态额外延迟 4 周期。物理 AXI burst/idle/吞吐未测。280 ns 为包含故障用例的整个 TB 时长。HOST 原生 C 编译检查提交结构 32 B、za 偏移 28 和 ioctl nr/size。

当前只签收 W0 叶核心 RTL 定向。V06-02 仍在开发；下一项将经授权的较长 extent 按页/长度拆分并接连续命令调度，联测真实 IP 的连续 CMD/STS、计数、fault 和单 job IRQ。板包前核对 BD/DT、真实互连停写、驱动与 IRQ 生命周期，永久隔离不得以局部 reset 绕过。SYNTH/ROUTE/BOARD/PERF 未签收；W1～W3 及完整回归 deferred。
