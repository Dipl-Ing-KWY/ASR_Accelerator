# P3-002 固定投影内核提交与 TX 快照验收

2026-11-24 · M5.S02/S03/S04 · `deployable=false`

驱动支持 `SUBMIT_FIXED` 和 `DISCARD_FIXED`，HAL 显式调用。提交使用编译进内核的固定工作表，只传投影 ID、表 SHA-256 和同一打开文件下的三份 Buffer 身份。驱动拒绝仍有映射的 TX，锁内建立私有 coherent 快照并保留原始对象引用。回执复制成功后发布 token。回执失败时撤销槽、快照、计费与引用。该 token 表示 staging 接受，DMA 执行和输出发布属于下一阶段。[固定提交合同](../../../docs/spec/implementation/M5_P3_002_FIXED_SUBMIT.md)

| 验收 | 结果 |
|---|---|
| 内核核心 | 使用替身服务运行真实 C 提交源码，核对逻辑快照内容、独立存储及零页尾，检查活动映射、固定身份、角色、长度、容量及非法 PARAM 拒绝。回执复制失败、复制期间设备移除、丢弃保留任务和关闭清理通过 |
| HAL 交接 | Ubuntu 上系统调用替身覆盖两处投影，检查摘要、角色、清零字段和 token。篡改回执返回 EPROTO 并释放 staging。既有 QUERY/ALLOC/TX mmap 回归通过 |
| 内存与 ABI | 内核核心和 HAL 不可变交接的主机替身通过 ASan/UBSan。新旧 ABI 检查通过。Cortex-A9 Linux hard-float smoke 及 HAL 测试通过交叉链接 |
| 目标内核 | Xilinx Linux `6.12.40-xilinx-g31626ef92ff1` 上 Kbuild `W=1` 与 MODPOST 通过。开发板运行待验 |
| 原有数据回归 | P1-006 双投影的 192 个 work 和 1,536 条输出行拷贝描述通过 |

4 KiB 页下，`/out` 最低 coherent 计费为 **7,516,160 B（约 7.17 MiB）**，FFN 输出投影为 **2,011,136 B**。计算含三份原始分配和额外一份 TX 快照。现有 4 MiB 为 P1-006 的逻辑 staging 预算，板级池配置和 CMA 可用量仍须实测。[容量推导](../../../docs/spec/implementation/M5_P3_002_FIXED_SUBMIT.md#7-容量账本与当前-profile-的实际需求)

[运行清单](manifest.json) · [目标内核及核心测试日志](raw/linux-final.log) · [HAL 提交及内存检查日志](raw/linux-hal-reply.log)

## 复跑

在 Linux 工具链环境中从项目根目录运行。生成表取自项目里的 P1-006 发布包。每次选用新目录。

```bash
run_dir="$PWD/build/tests/fixed-submit-replay"
mkdir "$run_dir"
python3 scripts/model_preparation/generate_hal_projection_tables.py --kernel \
  --output "$run_dir/asr_kernel_projection_tables.inc"
bash scripts/verification/run_p3_002_fixed_submit_core.sh "$run_dir" "$run_dir/core"
gcc -std=c11 -Wall -Wextra -Werror -pedantic -I ps/include -I "$run_dir" \
  tests/dma/board/p3_002_fixed_submit_smoke.c -o "$run_dir/fixed_submit_smoke"
"$run_dir/fixed_submit_smoke" --abi-only
```

模块交叉构建入口为 [build_p3_002_staging.sh](../../../scripts/build/build_p3_002_staging.sh)。第四个参数可传入已生成的内核表，省略时由发布包现场生成。构建产物位于 `build/arm/p3_002_fixed_submit/final/`。

## 剩余验收

开发板上的真实 coherent allocation、VMA 并发、回执缺页及池计费待验证。当前实现只保留任务数据。后续 M6 控制与 M5 executor 需要建立 RX armed、三方完成、期限、恢复及结果发布，再接入 ORT Custom Op。
