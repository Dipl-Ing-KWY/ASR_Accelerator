# V06-00 离线基线

起点与远端 develop 均为 75e7c64327cacc14ede83c2f2bc6590bbfc9344e，计划 blob 5f5fc749148ef91d0a49c1ec367cd3865c0056b5。工作树接手时干净，未见 V06 既有报告。

从仓库根运行以下命令。manifest 为实际输出，含 oracle、原模型、capture、fixture、A、B、panel、INT64 和 row-major C 的 SHA-256。输入使用历史真实 capture 和 initializer 导出的字节；本次未运行原模型。模型身份来自冻结 fixture。

    python scripts/benchmark/matrix_job_baseline.py --out build/v06-baseline
    cmp build/v06-baseline/baseline_manifest.json reports/P7-001/20261202-v06-00-baseline/manifest.json

HOST 已逐元素匹配冻结 U0a tile 顺序 Golden。OUT/FFN3 的 A 分别为 77824/20480 B，B 为 466944/122880 B，C 均为 24576 B。B 一次性 panel 化不改变总容量；每 panel 为 38912/10240 B。单次读 A、B 并写 C 的逻辑总量为 737280 B，相对历史 T5 TX+RX 1327488 B 减少 590208 B。这是固定调度的字节预算。清单中地址是每个 buffer 的相对起始偏移，无设备映射。逻辑向量数 73728，当前板上 fire 未采集。

历史证据：[V05-01](../20261202-v05-01-baseline/summary.md) 的 T5/U2/U6 XSim（48 work），[V05-02](../../P7-002/20261202-v05-02-offline/summary.md) 的显式 BTT19 候选，[目标内核对象](../20261202-v05-03-kbuild/summary.md) 和[历史板端配对](../../P7-003/20261201-u8-int8-100mhz/summary.md)。CPU_ONLY 是端到端分母；BTT19 的 group 开关和 T5 的旧包使用各自身份。本次无部署 hash。目标 Linux 6.12.40-xilinx-g31626ef92ff1，工作区无目标 Module.symvers，旧对象编译不能签收模块。

任务状态见[唯一状态表](../../../docs/DEVELOPMENT_PLAN_V0.6.md#v06-当前开发状态)。deferred_tests：当前 RTL/SYNTH/ROUTE、全量回归。BOARD/PERF BLOCKED：无已验证板连接、匹配 bitstream/overlay/ko 与实读 FCLK0。板包就绪后由单 owner 先用 tests/dma/board/check_navigator_t5_fclk100.sh 核验 T5 时钟并核对身份，再用 tests/dma/board/run_p4_005_projection_replay.sh 回放；同一录音 CPU_ONLY/T5、可安全运行的 BTT19、HP0 分方向带宽、CPU coherent copy/guard 成本、两级 AXIS 与 M8 计数仍待取证。
