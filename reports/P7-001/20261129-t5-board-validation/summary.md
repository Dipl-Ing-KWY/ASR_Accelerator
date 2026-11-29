# T5 配对板级检查器交付报告

| 项目 | 值 |
|---|---|
| Task ID | P7-001 / T5 W8 panel-cache board pair checker |
| Task Status | **IN_PROGRESS**（检查器完成；真实 T5 board/performance 尚未执行） |
| Owner Role | Verification / Integration |
| Objective | 独立复核 T3 overlap 基线与 T5 A-panel 候选的两路 16×16 投影板端记录。 |

## 输入规格与快照

- 冻结 T5 契约：`reports/P4-003/20261129-throughput-t5-20261128T235649Z/contract.md`，SHA-256 `124ae005dc2791a7c742a93fefdfe194149c719956cb99305cbe4918ada3f193`；task package SHA-256 `707b070768c62a303fcf0dac127f580cc73f9c5b047e2ec11d01c553fb09aaee`。
- T5 contract version v1.0，候选 `deployable=false`；固定身份为 FIXTURE/ABI/BUILD/CONFIG=`F6051000/80000002/F6050001/F6050301`。
- 独立 Golden 来源为 P1-006 16×16 frozen bundle `D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate/manifest.json`，manifest SHA-256 `d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde`。只读该 bundle 的 `p1/p2/schedule.json`、`output_packets.bin` 和 manifest hash；每个 tile 按固定 copy plan 重建 32×192 INT32 aggregate。
- 验证代码基准 commit: `f6a95ba7fa6172e9631dd98e2ebac0f52ba08540`。正式检查器 patch snapshot SHA-256 记录在 `raw/snapshot.json`，路径 `tests/dma/board/check_t5_navigator_board_pair.py`；提交号见最终交接。
- T3 历史板端 overlap 镜像/验证来源：P7-001 报告 commit `3ccecfc0ee544f6142f417022a476ef1af08361f`，fixture `f6001000`、M6 ABI/BUILD/CONFIG=`80000001/F6000010/F6000310`。其原始日志位于 `D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t3/reports/P7-001/20261129-t3-board-validation/raw/t3-ab-01/`。
- 本报告中的 `panel-*` 日志明确为从历史 T3 trace 派生的**合成解析器 fixture**，不能代表 T5 板测。来源与每个输出文件哈希见 `raw/campaign-fixtures/fixture-manifest.json`。

## 独立判据

W8 16×16 表为每节点 24 work，block 1/2、shape 1、每个输出 tile 1,024 B。输出 Golden 不从板端结果或生成器输出推导。T3 overlap 发送完整输入包（OUT 77,832 B、FFN3 20,488 B）。T5 每节点 work 0 和 12 为 FILL，使用完整输入包；其它 22 work 为 HIT，仅发送 8 B PARAM 加每 K slice 的 1,024 B B tile：OUT 38,920 B、FFN3 10,248 B。每 work 校验 TX/RX/M6 三类完成、接收实长 1,024 B、Golden/guard 状态、work 顺序、T5 FILL/HIT 次数和汇总流量。

全量 expected RX 是 24 个 16×16 tile 经 schedule copy plan 放回 32×192 INT32 tensor。T3 与 T5 对同节点必须有相同 aggregate SHA-256。安全退出记录要求 MM2S/S2MM 停止、callbacks/IRQ drain、M6 reset、buffer/channel/firmware 释放。FIXTURE/M6 身份必须与当前 profile 一致。真实 package campaign 中，host checker 读取 runner 的 initial/overlap-before/after/panel-before/after/restored 六个状态快照，要求 boot_id 为同一个 UUID，并要求 restore.result 精确为 RESTORED_JOINT_IDLE；合成 fixture 不混入这些板端生命周期证据。

## 验收状态

| 类别 | 状态 | 证据 / 边界 |
|---|---|---|
| P1-006 schedule/Golden 输入身份 | PASS | manifest、schedule、Golden 文件 hash 均由 checker 核对；聚合通过独立 copy-plan 构造 |
| T3 overlap 历史板端记录 | PASS（历史记录重检） | `raw/campaign-fixtures/overlap-{out,ffn3}/{terminal,full}.log`，来源为既有 T3 板测；不重新宣称新增板测 |
| T5 parser 正向组合 | PASS（合成 fixture） | `raw/campaign-fixtures/panel-{out,ffn3}/{terminal,full}.log`；T5 ID/短包/FILL-HIT 字段由转换脚本修改，不是硬件输出 |
| Checker 负例 | PASS | `raw/negative-tests.log`：T5 work table 将 HIT 错标 FILL、篡改 aggregate digest 均按预期 exit 1；显式 package 模式缺少恢复记录也 exit 1；`raw/timing-restoration-negative-tests.log` 检查缺失 RX、PL 输入长度不匹配、完成早于 START、boot ID 不同和 restore 失败 |
| 时间戳与恢复判据 | PASS（合成 predicate cases） | 每个 run 保留 24 work 的 START 与 PL/TX/RX 原始 ns、START→PL IRQ / START→最后完成的逐项时延和总和；另报 OUT+FFN3 双路和。生命周期校验仅在实际 package 标记出现时强制；当前未有实际 T5 package campaign |
| Python 语法检查 | PASS | `raw/checker-positive.log` 记录 `py_compile` 与正向命令；命令从 T5 隔离工作树目录执行 |
| 冻结 T5 EDGE_ONLY XSim | PASS | `f6a95ba7fa6172e9631dd98e2ebac0f52ba08540` 和更新快照 `2820bea74ec1554f15edfbea53a5cd1a8dc223af` 均通过 cold HIT、Za 错误仅计 PARAM、同低 32 位的新 generation FILL 重建。最新命令/日志/输入快照见 `raw/edge-only-r3-command.log` 与 `raw/edge-only-r3/`；前次证据保留在 `raw/edge-only/`。 |
| T5 实际板端 RX/三完成/最终停机 | NOT_RUN | 当前没有 T5 实板日志；本次未访问开发板或 VM。不可将 T3 历史或 T5 合成 fixture 作为 T5 board PASS |
| T5 same-boot 配对与联合恢复 | NOT_RUN（无真实 T5 package campaign） | checker 已冻结约束：六个 runner 状态快照必须有同一 UUID boot ID，且 `restore.result=RESTORED_JOINT_IDLE`；当前未有真实 campaign 证据 |
| T5 ARM32 modules / DT | PASS | [P7-001 integration report](../20261129-t5-board-integration/summary.md) 中 ARM32 Kbuild 与 DTBO 记录 |
| T5 系统 route | IN_PROGRESS | [Vivado execution record](../20261129-t5-board-integration/raw/vivado-execution.json)；route 当前仍在运行 |
| T5 M6-cycle 目标 | 合成 fixture 为 NOT_MET；实板 NOT_RUN | Fixture 中每 work 6,500 周期，48 work 合计 312,000，故 JSON 报 `NOT_MET`，但功能检查仍 exit 0。真实周期须由 T5 `M6_CYCLES` 记录计算。Cycle gate 与 timestamp window、Golden arithmetic 状态分开记录。 |
| 在线 Custom Op / 正式端到端性能 | NOT_RUN | HAL/ORT 接入和同 PCM 实板性能配对仍需后续证据 |

Board logs expose actual RX length and a board-side `golden=1` check, but do not contain raw RX bytes. This checker independently compares the logged aggregate digest against a schedule-derived oracle and verifies all 1,024-byte RX completions; it cannot independently byte-compare individual raw hardware RX payloads absent a payload dump. That evidence limitation is explicit and the report does not claim raw-byte capture.

## 文件与命令

- 新增 checker: [`check_t5_navigator_board_pair.py`](../../../tests/dma/board/check_t5_navigator_board_pair.py)
- 完整正向命令输出: `raw/checker-positive.log`
- 完整负向命令输出: `raw/negative-tests.log` 与 `raw/timing-restoration-negative-tests.log`
- EDGE_ONLY 新快照 `2820bea`: `raw/edge-only-r3/`；命令输出 `raw/edge-only-r3-command.log`
- 四组逐行完整 fixture 和 SHA-256: `raw/campaign-fixtures/`
- 合成转换器: `raw/synthesize_t5_pair_fixtures.py`
- 负例驱动器: `raw/run_checker_negative_cases.py`
- Checker JSON: `raw/checker-result.json`
- 每次输入/fixture hash: `raw/campaign-fixtures/fixture-manifest.json`
- EDGE_ONLY XSim 原始输出与源快照: `raw/edge-only/`
- EDGE_ONLY 命令和退出码: `raw/edge-only-command.log`

实际命令（PowerShell，checker 在 T5 隔离工作树根目录运行；Golden bundle 明确来自主仓库冻结产物）：

```powershell
python -m py_compile tests/dma/board/check_t5_navigator_board_pair.py
python tests/dma/board/check_t5_navigator_board_pair.py `
  --campaign-dir 'D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/reports/P7-001/20261129-t5-board-validation/raw/campaign-fixtures' `
  --bundle 'D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate' `
  --result-json 'D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/reports/P7-001/20261129-t5-board-validation/raw/checker-result.json'
```

真实板测复核时额外提供 T3 历史 kit 与 T5 delta package，checker 会将根目录 `overlap.image.sha256`、`overlap.software.sha256`、`panel.image.sha256`、`panel.software.sha256` 与包内 `manifest.json`/`SHA256SUMS` 交叉核对，并强制校验 runner lifecycle 文件与恢复状态：

```powershell
python tests/dma/board/check_t5_navigator_board_pair.py `
  --campaign-dir <evidence-dir> `
  --bundle D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate `
  --t3-kit <frozen-T3-kit> --t5-package <T5-delta-package> `
  --result-json <evidence-dir>/host-check.json
```

每个 run 的时间统计来自 `START` 和 `EVENT kind=PL/TX/RX` 原始日志；按 tag 绑定到已通过 `WORK_COMPLETE`/summary 长度检查的 work，并要求 PL IRQ `in` 字节数一致。JSON 保留绝对时间与逐 work duration，报告 OUT+FFN3 每组总和；这些诊断纳秒值不折算或替代 M6 周期。实际包模式还必须包含 `initial.txt`、`overlap-before.txt`、`overlap-after.txt`、`panel-before.txt`、`panel-after.txt`、`restored.txt`，boot UUID 一致，并且 `restore.result` 精确为 `RESTORED_JOINT_IDLE`。T5 记录还需包含每 run 的 24 条 `TABLE`（cache_cmd 1/2）、非零 64-bit `JOB_GEN`、复位清零读回，以及 24 条 `M6_CYCLES tag=... cycles=... complete_ns=... lo=... hi=...`。M6 cycle 总量只报告实际硬件计数；超过 300,000 周期会标为 `NOT_MET`，但不会抹除 TX/RX/M6、Golden 和安全停止的功能结果。

Fixtures 由 `python reports/P7-001/20261129-t5-board-validation/raw/synthesize_t5_pair_fixtures.py` 在 T5 task workspace 中产生。负例由 `python reports/P7-001/20261129-t5-board-validation/raw/run_checker_negative_cases.py` 运行。完整输出保存在报告 raw 目录。

## 后续交接

检查器适用于四个目录 `overlap-out`、`overlap-ffn3`、`panel-out`、`panel-ffn3`，每个包含板端的 `terminal.log` 与 `full.log`。真正的 T5 板端记录就绪后，使用相同 bundle 与命令重跑；只有 T5 两路真实记录、host checker 的 same-boot 与安全恢复检查都通过后才能关闭板测项。整机性能结论另按 P7-001/T-PERF-01 记录，不能由本诊断包的每 work 结果推导。
