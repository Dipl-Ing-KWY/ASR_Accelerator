# T3 Navigator 实板串行与双缓冲对照

2026-11-29，100 MHz W8 16×16，17 位 Simple DMA。同一次启动、相同 PetaLinux ARM32 内核、M6 配置、驱动、固定输入和 INT32 Golden。候选为 `3ccecfc0ee544f6142f417022a476ef1af08361f` 构建的 `OVERLAP_LOAD=1` 镜像。板端验证了压缩包和额外上传的修订脚本 SHA-256。串行与候选镜像各验证 OUT、FFN3 每个 24 work，共 96 work。

四组均通过逐 work 物理收发长度、DMA TX/RX 和 M6 完成、逐 tile 及聚合 Golden、模块安全停止。串行和双缓冲各发送 2,359,680 B，接收 49,152 B。板端执行 exit 0，宿主独立检查 exit 0。

| 投影 | START 到 PL IRQ 串行→双缓冲 | START 到三方完成串行→双缓冲 |
|---|---:|---:|
| OUT | 8.549→6.695 ms（减少 21.7%） | 10.437→9.265 ms（减少 11.2%） |
| FFN3 | 3.697→3.394 ms（减少 8.2%） | 5.504→5.516 ms（增加 0.2%） |
| 共 48 work | 12.246→10.088 ms（减少 17.6%） | 15.941→14.781 ms（减少 7.3%） |

时间为诊断驱动在同版获知的 24/48 个 START→事件窗口之和。每版执行一次。硬件 M6 周期、ORT 与流式端到端配对归后续 T0b。

板卡初始 FPGA Manager 为 unknown，overlay 为空。使用旧的冻结 8×8 joint + mic 镜像建立已知空闲基线，再运行两版。运行结束后恢复该镜像、两份 overlay 和 16 位 BTT，并复查诊断设备和模块已释放。overlay 移除时仍有已知 OF 属性生命周期警告，与既有 Issue #10 一致。

[设备预检](raw/preflight.log) · [运行记录](raw/campaign.log) · [逐 work 检查和时间](raw/checker.json) · [恢复复查](raw/postflight.log) · [板端证据目录](raw/t3-ab-01/restore.result)
