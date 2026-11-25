# P5-002 / M4.S01 Windows 离线启动验收

启动器先核对由调用方提供的包外 manifest SHA-256，再检查模型、词表、两份固定工作表、生成表、特征格式、目标架构、运行版本和包内 DLL。完整校验后，以绝对路径启动单模式 sherpa 文件程序。`CPU_ONLY` 只创建原图会话，`OFFLINE_FIXED` 只创建派生图会话并明确注入 PS 固定投影后端。两者均不访问设备。`HYBRID`、`CUSTOM_REF` 和未知模式在读取包前拒绝。[离线合同](../../../docs/spec/implementation/M4_P5_002_OFFLINE_STARTUP.md) · [启动器](../../../ps/app/runtime/bundle_loader.py) · [单模式程序](../../../ps/app/runtime/sherpa_file_main.cc)

| 范围 | 结果 | 证据 |
|---|---|---|
| Windows 实际启动 | 两段锁定语音分别以两个模式完整回放，共四次成功。包和语音路径含中文与空格。每次均为 9 次 Decode，转写与锁定基线逐字一致。 | [构建](raw/windows-build.json) · [回放记录](raw/windows-replay.json) |
| 启动拒绝 | 独立套件 15 个通过，1 个因当前权限跳过文件符号链接。实际 NTFS junction 的 reparse 拒绝通过。通过包副本的 6 个真实负例覆盖错摘要、HYBRID、改图、工作表、运行库和额外 DLL。 | [独立套件](raw/unit.log) · [junction](raw/junction.log) · [真实包负例](raw/real-negative.json) |
| 既有 sherpa 取消回归 | 从本轮 Windows 构建运行原测试入口，两个样本的 RESET 与新一代重放仍通过。 | [回归记录](raw/sherpa-regression.json) |
| 离线交付 | 按验收通过时的摘要核对发布副本，从另一个工作目录启动并完成固定投影回放。 | [离线包](../../../artifacts/offline/20261125-p5-002-windows-x64) · [发布副本日志](raw/published.log) |

本轮 Windows 版依赖 Python 3.11、支持应用 UTF-8 代码页的 Windows x64 和匹配 ONNX Runtime 的系统 MSVC 运行库。使用独立验收记录中的摘要作信任锚，交付目录在校验与启动之间保持只读。包是 PS 回放交付，`deployable=false`。ARM32 原生启动门禁、设备 caps/bitstream/驱动匹配、真实 DMA 和 HYBRID 验收均待完成。[快照与命令](manifest.json)
