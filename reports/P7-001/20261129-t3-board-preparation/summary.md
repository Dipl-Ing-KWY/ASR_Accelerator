# T3 Navigator 上板准备

本次优先准备 W8 16×16 串行与 T3 双缓冲的实板 A/B。两版采用相同的 100 MHz FCLK、17-bit Simple DMA、M6 ABI、固定工作表、Golden 和 ARM32 诊断模块。T3 的 `OVERLAP_LOAD=1` 仅改变片内装载调度，镜像以不同的文件 SHA-256 和 bitstream USERID 标识；GPIO fixture ID 保持原 ABI 值。

## 上板流程

1. 使用通过打包检查的完整候选目录或压缩包。用 SFTP、串口文件工具或 SD 卡复制，再在板端解包到本地可读目录。启动来源为已安装的 Navigator PetaLinux，内核 `6.12.40-xilinx-g31626ef92ff1`。
2. 从已验收的 8×8 joint + mic overlay 空闲状态开始。由唯一板卡操作者在 root shell 运行 `sh ./run_t3_navigator_board_pair.sh /tmp/t3-ab-01 --run-t3-board-pair`。入口校验全部文件、内核、DMA provider、overlay 状态和模块空闲。已有 firmware 路径上的不同内容会拒绝覆盖。
3. 先运行 16×16 串行，再运行 T3 双缓冲。每版依次检查 OUT 和 FFN3 的全部 24 work、实际长度、三方完成、逐 tile 与聚合 Golden，以及模块停止和卸载。成功后复原原 joint 镜像和 mic overlay。若无法证明资源已安全停止，保留板态、串口和证据目录，交由操作者按项目的协调复位流程处理。
4. 拷回证据目录，用 `python check_t3_navigator_board_pair.py <证据目录> --package <包目录>` 检查镜像身份、同一次启动、Golden、实际长度与恢复，输出逐 work 的 START 到 PL IRQ 和三方完成软件时间。该诊断口径不替代硬件 M6 周期、Custom Op 或语音链路性能。T0b 的同 PCM、线程数、CPU/W8 配对另做。

## 边界和证据

本轮所有操作在主机完成。JTAG 下载、Linux FPGA Manager 切换、SD 写入和实板验收均未运行。T4 与 T5 继续保留在各自分支，首次上板前各需匹配 ARM32 HAL/驱动和部署配置。

[诊断脚本](../../../tests/dma/board/run_t3_navigator_board_pair.sh) · [独立检查器](../../../tests/dma/board/check_t3_navigator_board_pair.py) · [历史串行 Golden 复核](raw/historical-golden-recheck.log) · [Vivado 启动脚本](raw/build-board.ps1) · [打包入口](raw/package-board.ps1)
