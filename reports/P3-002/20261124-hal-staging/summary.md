# P3-002 固定投影 HAL 与 Linux staging 验收

2026-11-24 · M5.S04 · `deployable=false`

HAL 从经验证的 P1-006 包生成固定工作表。运行时接收 U8 激活、S8 权重和动态 Za，构造自有 TX 快照并返回工作描述和输出行拷贝计划。Linux staging 客户端按驱动上报的页大小和可用容量预检 TX、RX、aggregate。三块分配成功后仅临时映射 TX，写完后解除映射。HAL 对象负责回收分配和关闭文件。[HAL 合同](../../../docs/spec/implementation/M5_P3_002_HAL_STAGING.md) · [M3 参考包](../../P1-006/20261123-navigator-8x8-reference/summary.md)

| 验收 | 实际结果 |
|---|---|
| 固定表与打包 | 两处真实投影共 192 个 work、1,536 条输出行描述逐项匹配。4,730,880 B 的完整 TX slots 与发布包逐字节一致，包括对齐间隙 |
| 输入和快照 | 改变激活、权重及 Za 后与独立 Python 参考 pack 匹配，两处投影的 Za=0 和 255 均通过。原始输入被修改后，已准备 TX 保持原值。非法 shape、空指针、错误长度和无效索引被拒绝 |
| 源文件身份 | 篡改工作表、包字节或 profile hash 后，生成器拒绝且未创建表 |
| Linux staging | Ubuntu 22.04 上使用系统调用替身，核对三角色、页舍入、TX 写入及零尾部、先 unmap 后回收。预检失败、分配失败、映射失败及异常回执路径通过。ASan/UBSan 与泄漏检查通过 |
| Cortex-A9 | GCC 13.4 生成 ARM32 `libasr_hal.a`，同一套 staging 测试交叉链接通过。ELF 硬浮点属性核验通过，目标执行待验 |

[运行清单](manifest.json) · [工作表与打包日志](raw/planner-referee/test.log) · [Linux staging 与内存检查日志](raw/linux-staging-final.log)

## 复跑

在项目根目录使用带 NumPy 和 ONNX 的 M3 Python 环境及支持 C++11 的编译器。每次为报告和输出指定新目录。

```powershell
$cxx = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
& build/host/m3_pc_venv/Scripts/python.exe scripts/verification/run_p3_002_hal.py `
  --cxx $cxx --output-dir reports/P3-002/hal-replay --build-dir build/tests/hal-replay
```

在 Linux 中构建并使用替身复跑。生成的表可由主机从发布包生成后复制到 Linux 的构建目录。

```bash
build_dir="$PWD/build/host/hal-replay"
mkdir "$build_dir"
python3 scripts/model_preparation/generate_hal_projection_tables.py \
  --output "$build_dir/hal_projection_tables.inc"
make -C ps/pl_hal OUT="$build_dir" TABLE_DIR="$build_dir"
g++ -std=c++11 -Wall -Wextra -Werror -pedantic -I ps/pl_hal -I ps/include \
  tests/dma/mock/test_hal_linux_staging.cc "$build_dir/libasr_hal.a" \
  -Wl,--wrap=open64,--wrap=ioctl,--wrap=mmap64,--wrap=munmap,--wrap=close \
  -o "$build_dir/test_hal_linux_staging"
"$build_dir/test_hal_linux_staging"
```

## 剩余验收

真实 `/dev/asr-staging` 分配、映射和引用回收待上板执行。独立 TX 快照只覆盖 HAL 对象，正式 submit 须在内核建立不可变设备输入并取得合法引用。内核 job 提交、DMA 完成、输出发布和 Custom Op 端到端调用沿 P3-002/P3-004/P5-001 继续验收。
