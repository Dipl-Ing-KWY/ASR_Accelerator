# P8-002 主机会话管理与 mock RuntimeBridge

基线 `3fb9819`，M9 v0.1。实现单活动会话、命令幂等与控制记录预留、有限窗口准入、Ready 后启用输入、提前 stop 的健康空 EOF、运行时裁决的 abort/final 竞态，以及终止证据和 journal 提交完成前的活动会话隔离。范围仅主机，`deployable=false`。

| 执行方 | 所有权 |
|---|---|
| SessionManager | 单一串行 owner，处理命令、带 session 身份的期限、journal 确认与 runtime 事件，决定状态。所有接口与快照读均由该 owner 调用。 |
| RuntimeBridge | 拥有控制与结果接口。mock 使用有界槽保存 Ready、EOF、最新 partial、final、abort 裁决和终止证据。正式 M4 适配待接。 |
| SessionJournal | 保存命令与终态。当前用测试替身，真实 writer 由 P8-003 实现。命令先写入才触发 runtime，终态事务必须同时提交 final/ended 和适用命令结果。 |

RuntimeBridge 和 journal 的提交入口只入队。完成回调投递到 session owner，不同步重入或等待 I/O。journal 结果未知时，保留活动会话并封闭新 start。收到 writer 已隔离且原终态未提交的确证后，允许用保留证据写入失败终态；已提交的原事务保留原结果。真实 writer fencing、SQLite 崩溃恢复与重启回读待 P8-003。

独立 10 个主机场景通过。覆盖双 start、命令重试及冲突、历史 no-op 与预留、提前停机空 final、两种 abort/final 顺序、缺少 DMA 停写证据、事务结果未知及重试、迟到期限和超长 final。另有 12 项静态 wire 回归通过。ASan/UBSan 通过，运行容器无法启动 LeakSanitizer，复跑设置 `ASAN_OPTIONS=detect_leaks=0`。这不提供泄漏检测结果。

```sh
python3 scripts/verification/run_p8_002_session_manager.py \
  --output-dir build/tests/p8-002-host
ASAN_OPTIONS=detect_leaks=0 python3 scripts/verification/run_p8_002_session_manager.py \
  --sanitize --output-dir build/tests/p8-002-sanitized
```

T-APP-02～05 获得 mock 子项证据。真实 M4 文件/JSONL、领航者有限实麦和 PetaLinux 平台验收未运行，底层停采能力仍按 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2) 和 [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7) 跟踪。
