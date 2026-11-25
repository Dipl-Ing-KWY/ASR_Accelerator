# P2-004 Linux 只读归档验收

`asr_mic_archive` 校验录音长度、24 位符号扩展与 CRC，保存独立的 CPU 副本。归档只安装一次，要求 session 与 seal 的身份和内容一致，并取得完整的安全释放证明。系统保留只读 open、read、seek 和 release 接口。[实现](../../../ps/driver/asr_mic_archive.c) · [接口与生命周期](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md#66-下一ps小片linux只读archive生命周期)

Ubuntu 22.04 x86_64 的 5.15.0-203 真内核装载独立的合成夹具。验证了 short 32,768 和 long 1,048,576 字节的完全读取、四种失败状态、重复发布拒绝、并发 open 与注销、同一个打开文件的并发读取，以及保护页引起的全部和部分用户拷贝失败。测试通过两组不同的独立逐字节与 CRC 校验。[真实 VFS 回归](raw/vm-archive.log) · [测试入口](../../../scripts/verification/run_p2_004_mic_archive.sh)

复核将 `published` 明确为历史发布状态。注销设备后该字段保持 1，registry 引用清零，两个已打开的文件继续读到完整数据。持有文件时 `rmmod` 拒绝卸载。最后关闭后 get/put 平衡、记录与归档字节清零，夹具正常卸载。[引用账本和卸载日志](raw/vm-archive.log)

PetaLinux 6.12.40 ARMv7 通过 `W=1` 交叉编译与 `MODPOST`。真实归档使用的采集、DMA、IRQ 和 ARM 内核运行留待接板。[命令、环境与源码哈希](manifest.json)

联调从 Ubuntu 字符设备实际读取两种模式的 PCM，逐字节匹配独立 oracle 的哈希，再生成 WAV 和证据 JSON。QEMU Cortex-A9 用户态读取归档文件，分别输出 2,731 和 87,382 个波形样本，各有一次 EOF，归还次数分别为 2 和 64。[整链执行日志](raw/vm-archive-pipeline.log)
