# V05-05 连续 K 单因素离线对照

从 `develop` `8c375a6cfc99d05ea643f9c8394d12d2397e0bc1` 开始，复用历史 U5 整 K 计算及当前 U6 结果打包器。U3 仅通过两个默认关闭的 `CONTINUOUS_K` 参数把开关传到既有 M7/M8，生产板顶层维持 K64。U4 只在独立 M7/M8 测试接缝比较 K64 请求和每 tile 一次完整 K 请求。两对比较各自保持 fixture、RTL 源和结果判据相同，输入按冻结 U0a 真实双投影生成。INT8、16×16、100 MHz 保持原配置。[历史 U5](../20261201-u5-int8/summary.md) · [历史 U6](../20261201-u6-int8/summary.md) · [U4 离线交付](../20261202-v05-04-u4/summary.md)

| 同边界回放 | K64（拍） | 连续 K（拍） | 周期变化 |
|---|---:|---:|---:|
| U3，M6，无人工背压 | 183,288 | 183,288 | 0% |
| U3，M6，固定输入/输出背压 | 188,518 | 188,518 | 0% |
| U4，M7/M8 测试接缝，无人工背压 | 209,032 | 173,704 | −16.9% |

两条路径共计均为 73,728 个有效 K 向量，连续 K 都使排空从 34,560 拍降为 1,440 拍。U3 无人工背压时，MAC 等待从 2,304 拍增至 82,528 拍，M6 窗口没有缩短，当前 BTT19 保持 K64。U4 无人工背压的 MAC 等待均为 48 拍，有效 K 拍比从 35.27% 升到 42.44%。U4+U5 在带背压回放中也通过，接缝耗时 179,337 拍。保留 U4+U5 用于实际整机筛选，当前 U4 尚为离线候选。

U3 的 START 到终态边界用 M6 ELAPSED_CYCLES 的 LO/HI 快照和每组 BUSY 监视器对账。MAC 等待是 M8 ready 而操作数 valid 未到，排空计数是 M8 不接收且已接收和已提交的 MAC 数不同。输出 gap/stall 与计算阶段可能重叠。U4 的接缝计时从测试发起组到测试 ACK，包含输入装载、内部 K 计算和 raw INT32 结果提交，范围内没有 M6、DMA 和 U6 结果打包。两条路径的窗口不用于横向比较速度。

两个 U3 模式分别逐组核对 TX/RX、全部结果与组末 TLAST，验证 tag、终态、中断清除、额外尾拍及取消时受背压的已承诺 beat。U4 保留相同 B bank 生命周期，逐字核对全部结果，并覆盖故障与取消后的在途输入排空。当前 U6 使用既有独立同步 RAM 叶判据复跑，256 个 INT32 的 128 beat 连续用 128 拍，另通过奇数尾项和两种 cancel 时 ready 配置。U6 跨 work 结果存储重叠尚未评估。

复跑先按构建输入归档生成当前 BTT19 profile，再用独立 U0a 生成四组 fixture。`raw` 中的 execution JSON 包含完整编译/运行命令和输入哈希。

```powershell
$inputs='build/u5-inputs'; New-Item -ItemType Directory $inputs
tar -xzf reports/P7-002/20261202-v05-02-offline/raw/r3-build-inputs.tar.gz -C $inputs
python scripts/model_preparation/generate_u3_btt19_group_profile.py --v05-platform --t5-profile "$inputs/t5/control_profile.json" --u3-control-pkg "$inputs/btt17/m6_control_params_pkg.sv" --t5-reference-constants "$inputs/t5/generated/p1006_reference_constants.sv" --out build/u5-u3-profile
python scripts/verification/prepare_u3_btt19_group_vectors.py --oracle-dir reports/P7-001/20261201-u2-t5-byte-02/oracle --group-ledger reports/P7-002/20261201-u3-int8/raw/group-ledger.json --out-dir build/u5-u3-fixture
python scripts/verification/run_u3_btt19_group_xsim.py --profile-dir build/u5-u3-profile --fixture-dir build/u5-u3-fixture --constants "$inputs/t5/generated/p1006_reference_constants.sv" --out-dir build/u5-u3-backpressure
```

对每个新输出目录重复运行，`--continuous-k` 启用完整 K，`--no-test-stalls` 关闭测试平台插入的等候。U4 复用上一项的生成与运行命令，使用同两个参数。终态输出、时钟、HP0 和真实 CPU_ONLY/HYBRID 配对留在统一验收，候选 `deployable=false`。[清单](manifest.json) · [风险 #22](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/22) · [风险 #23](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/23)
