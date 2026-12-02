# U3 BTT19 独立离线 RTL 验证

验证工作树：`D:/Github_Project/ASR_Accelerator-int8-btt19-20261202`，分支 `codex/int8-u3-btt19-20261202`。基准 HEAD 为 `9438d460fb6733fafe298fa98379715a158efd73`。正式 RTL 结果绑定在实现快照 `bc0781fcc4b88be0cf6dd9130405a4891effdce2`；组表生成修订为 `9d73a45d8cc7e27bb6d6d2d81e6c63b9a71d1a3e`，配置为 `profile-r3`。工作区后续报告提交没有改变这两个 RTL 文件；两文件 SHA-256 及 profile 包 hash 见 manifest。

冻结判据：[btt19-contract-draft.md](../20261201-u3-int8/btt19-contract-draft.md)，SHA-256 `73641B4042D0D92FEBCA550663D44B4C79880AC2ABFD0938C5276D4D1C40EB8C`。部署状态仍为 `deployable=false`。预期由 U0a 输入得到 4 个 selector × 12 叶、完整外部 TX/RX framing、48 个 INT32 结果及 tile-major 输出；软件/RTL 离线验证不替代 DMA/provider、板级、PPA 或发布验收。

## 验收状态

| 验收项 | 状态 | 证据 |
|---|---|---|
| U0a 独立账本与四组几何/字节/顺序复核 | PASS | [参考日志](raw/preimplementation-reference.log)；冻结账本 `group-ledger.json` SHA-256 `ACC490A3D554515D3FB2533744D6BF57C02BF84173B82C8B21E995B1B0FB8504` |
| 独立算术向量来源 | PASS | U0a ledger SHA-256 `E512FB14D47C37224D6EAF7527696EF6705CA8AF9B4B639CCBFDAC3AFD31932C`；输入 SHA-256 `CCFE2B85F94F8248A55E5154BA9CEF44398D4ECC7C253C47509F2848E10C5132`；Golden SHA-256 `CCEE74D3D9602AA19AD8AB93E8D9A5AAE26AA00B1383A71A09DA26738A6DB487` |
| 向量拆包及每组双向切片哈希 | PASS | [向量转换器](../../../scripts/verification/prepare_u3_btt19_group_vectors.py)，SHA-256 `E7CC77325EE698A4B474A7810561F8BEFFC5A066ADB5B1235E52F354964CAA2F`；1278336 TX bytes = 159792 个 64 位 beat，49152 RX bytes = 12288 个 INT32；四组字节数和 TX/RX SHA 全匹配冻结账本 |
| 两节点相邻组 6×6 三方完成顺序参考判据 | PASS | 两节点 × 36 种相邻组顺序对，共 72 个完整两组轨迹；[判据脚本](raw/publication_permutations.py) SHA-256 `9661F0E55D3475E740B9917A34C91444A6BEEE4D409071AD030179D47B9B9925` |
| 独立 host 发布负例 | PASS | 错长度、重复/迟到/前代事件、第二组取消均保持未发布；[参考日志](raw/preimplementation-reference.log)。这部分不是 RTL 证据 |
| BTT19 RTL 编译/elaboration | PASS | Vivado Simulator 2025.2；[固定文件清单](raw/filelist-btt19-final.f)、[xvlog 日志](raw/xvlog-btt19-final.log)、[xelab 日志](raw/xelab-btt19-final.log) |
| 四个固定组、48 叶精确数据和 framing | PASS | [最终 XSim 日志](raw/xsim-btt19-final.log)：selector `0x80000010`～`0x80000013` 输出逐 beat 对应独立 U0a Golden，组 TX/RX 总量 `1278336 / 49152`，每组恰好一个已确认 DONE，外部末拍 TLAST 正确 |
| 错帧与同拍错误优先级 | PASS | 第一拍坏 TKEEP 产生 `ERR_M7_INPUT` 且无输出；在完整合法 TX TLAST、完整 RX 最后一拍后，利用待处理 `work_rsp` 作时序触发，在其被接受前握手一个额外 AXIS beat，结果为错误终态，无 DONE |
| 取消及背压稳定 | PASS | 输出 beat 背压期间提交 ABORT；已呈现 beat 在 ABORT 后仍稳定并握手，随后排空且以 ABORTED 结束，没有 DONE |
| 板级、DMA/provider、PPA、端到端与性能 | NOT_RUN | 本验证只覆盖离线 RTL；不宣称以上项目通过 |

正式功能判定使用的 bench：[tb_u3_btt19_group.sv](../../../pl/tb/integration/tb_u3_btt19_group.sv)，SHA-256 `2BF6E9247B82085ACD23A3ED6CBE1D17EE7AA59BDB2AEAF47F484424A1283011`。早期运行记录也已保留：首轮与第二轮问题都来自独立 bench 的激励/轮询/调度检查缺陷，未归类为 RTL 失败；最终运行使用上述 bench hash，所有正负场景通过。对应日志为 [首轮激励缺陷](raw/xsim-first-attempt-tb-defect.log)、[终态轮询修订前](raw/xsim-r3-first-four-groups-pass-negative-busy.log)、[响应注入 delta 修订前](raw/xsim-r3-four-groups-and-bad-keep-pass-tail-tb-sampling-fail.log)。

## 正式运行命令

工作目录：`build/tests/u3-btt19-verify-bc0781-r3`。

```powershell
xvlog -sv -work work -f filelist.f
xelab tb_u3_btt19_group -s u3_btt19_group -timescale 1ns/1ps
xsim --% u3_btt19_group --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex"
```

三条命令退出码均为 0。完整参数、绝对源码清单、工具版本、源码/包/向量 hash 与运行状态见 [manifest](manifest.json) 和 `raw/` 日志。
