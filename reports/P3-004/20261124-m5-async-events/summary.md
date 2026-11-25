# P3-004 M5.S06 异步完成核心验收

2026-11-24 · **事件归约子项 PASS** · `m5-async-events-v1` · `deployable=false`

`asr_completion.c` 归约独立的 TX、RX 和 M6 事件，绑定 epoch、job、work、HOST_TAG 和通道 cookie。只有三方成功、字节计数一致、输出已经复制且最后一个 work 已退役，executor 才能尝试发布 SUCCESS。发布边沿重新检查错误、取消和期限。wait 只读，执行和恢复期限由独立 tick 推进。[内部规格](../../../docs/spec/implementation/M5_P3_004_ASYNC_EVENTS.md) · [实现](../../../ps/driver/asr_completion.c)

| 验收范围 | 结果 |
|---|---|
| 完成与身份 | 六种事件顺序、partial 阶段禁止复制、RX 早到、双 cookie 匹配、重复/冲突、逐一篡改身份、退役 work 的晚到事件均通过。 |
| 取消与发布 | 两 work、单次复制与终态发布、最后组装边沿的错误/取消、先 close 与先 publish 两种锁序、wait 多观察者均通过。 |
| 期限与回收 | 无回调的虚拟 tick、work/job 恰边、恢复超期、迟到 copy 退役及释放证据、所有 62 种非空不完整停止证明子集均通过。OFFLINE 结果保持，迟到完整证明仅开放独立的回收资格。 |
| 平台 | Windows LLVM-MinGW Clang、Ubuntu x64 GCC ASan/UBSan、领航者 ARM32 用户态重放均通过。同一核心另经 `W=1` 编译成目标 Linux 的 ARM EABI5 内核对象。 |

验收核对了非法 PL cookie 的格式错误、错身份与退役 work 的只读诊断、`wait` 的只读行为以及执行期限恰好到达时返回 BUSY 的 `begin_work`。回收须等全部停止证明。两组子 Agent 按同一规格修订后分别复跑。[Windows 独立结果](raw/windows-results.json) · [裁判停止证明枚举](raw/referee-proof.log) · [Linux Sanitizer](raw/linux-sanitized.log) · [ARM32 用户态](raw/armhf-board.log) · [目标内核编译](raw/arm-kbuild.log)

## 复跑与剩余验收

```powershell
python scripts/verification/run_p3_004_completion_tests.py --cc clang --output-dir build/tests/p3-004-completion-replay
```

本轮 ARM32 运行使用虚拟时钟和注入事实，板卡保持干净启动，无 PL 或 DMA 编程。真实 Linux 设备生命周期、fd 关闭和解绑、IRQ/DMA 回调持有真实引用、provider 阻塞期间的独立监督仍需通过异步 executor 验证。此前的实板联合探针已证明一条真实完成顺序和缺失 TX 时的停机复位。[联合板测](../20261124-navigator-m6-joint/summary.md) · [命令与哈希](manifest.json)
