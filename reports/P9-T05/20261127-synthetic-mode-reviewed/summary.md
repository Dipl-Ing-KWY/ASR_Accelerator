# P9-T05 的 M9.V01 合成事件验收

双驻留串行模式的控制核心在 Windows x64 和 Cortex-A9 ARM hard-float QEMU 上通过八组独立事件轨迹。接口和源代码通过架构复审。实现和测试由 [Windows 运行清单](manifest.json) 绑定，ARM 使用相同源码和判据。[ARM 仿真结果](arm-qemu.log)

- BOOT 顺序初始化模型，归还初始化借用即可进入 READY。
- 有限 ASR 的自然 EOF、final、模型静止、DMA 和队列证据全部齐备后，才能授予 TTS 许可。每次会话使用新的身份，迟到事件不能进入新代。
- 同一把控制锁裁决取消和工作移交。前端迟到失败不能改写已受理的取消，重复失败不能改写成功的计划。Run 未返回时仍可通知输出取消并确认输出侧静止。
- PCM 移交、M11 入队和非末段数字 ACK 分别核验。末段入队只触发一次 EOF。取消保存已经发送的物理帧数，并等待在途移交归还。
- 活动和等待请求有界，待交付终态保留配额。活动 owner 超期进入 FAULT，保持资源保护。关机等待有限 ASR 收尾和驻留 owner 的析构确认。

本次证据覆盖注入的 owner 事件。实际 M4/M10/M11 适配器、分阶段的单调时钟监督、串口 v2、单驻留路线和物理 ASR→TTS→ASR 往返仍待集成验收。实际计时器须按阶段绑定或在迁移阶段同步撤销旧回调。[M9B 规格](../../../docs/spec/09B_SPEECH_MODE_CONTROL.md) · [开放项 #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)
