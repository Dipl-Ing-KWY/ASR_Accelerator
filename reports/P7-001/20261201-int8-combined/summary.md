# U1 精确槽与 U2 复用组合的首次板上尝试

本次实测使用 Navigator 既有 T5 镜像，原图纯 CPU、T5、U2 和 U1+U2。输入为同一 19.114667 s 录音。配对结果未验收。

独立检查发现 ARM32 U2 r9 在关闭 stream trace 后没有上报两线程配置。r9 的原始 adapter 仅在开启 stream trace 时应用该线程设置。其无 trace 记录从性能比较排除。串口的一轮长命令随后超时，向前台测试发送中断后回到 Linux shell。回传截至中断的日志，记录了 overlay 和模块均卸载。最后的 b_cpu 缺少完整退出标记。

随后只重链接线程设置与 trace 解耦的 benchmark adapter。U2 原有固定节点构包、HAL、M3 生成表和内核候选不变。构建脚本及 ELF 产物身份保存在 raw/relink-u2.sh 和 raw/relink-u2.log。修正版按三个输入、两轮顺序相反的 trace-off 方式在 U8 下独立记录。

- [原始部分回传](raw/u1u2-combined-live-01.tgz)，SHA-256 0a243f18a4133f74f9f5433baa65d18b3157480a39ecc1306a4adfe960fc06d6。
- [首次独立检查失败](raw/first-run-check.log) · [串口中断及恢复](raw/com6-after-timeout.log) · [板端状态核对](raw/board-recovery.log)。
