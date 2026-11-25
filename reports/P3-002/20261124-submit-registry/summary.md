# P3-002 PS 提交预检与 Buffer 生命周期验收

2026-11-24 · M5.S02/S03 主机参考及 S04 提交交接 · `deployable=false`

实现固定工作表校验、输入/RX/输出角色、容量账本、单在途提交和引用回收。预检拒绝错误身份、越界、溢出、非法覆盖和角色不符。接受时一次性锁定三个 Buffer，保存经校验的 slice 描述，并使用实例持有的可信工作表。[实现合同](../../../docs/spec/implementation/M5_P3_002_SUBMIT_MOCK.md) · [实现源码](../../../ps/driver/asr_submit_mock.c)

## 验收结果

| 范围 | 结果 |
|---|---|
| 固定表预检 | 两处 8×8 投影各 96 个 work。Python 从受校验的 P1-006 表生成夹具，并独立核对逐行 copy plan。C 测试核对每个 work 的字段及提交后快照 |
| 负例与容量 | 核对错误表身份、错误 owner/generation、布局重叠、偏移和长度、整数溢出，以及 pool 和 staging 的上限与超界。失败保留 token 和引用 |
| Buffer 生命周期 | 覆盖重复/旧完成、WAIT_EXPIRED、取消优先级、close 后延迟回收及 OFFLINE 保留 pin。旧 SUCCESS 不能给重用的输出 Buffer 授予读资格 |
| Windows 执行 | MinGW GCC 6.3.0 和 LLVM Clang 22.1.8 均通过严格 C11 编译和独立测试 |
| ARM32 Linux 交叉构建 | Vivado 2025.2 附带的 GCC 13.4.0 编译并链接相同用例。ELF 验证为 ARMv7、ELF32、hard-float，解释器为 `/lib/ld-linux-armhf.so.3`。目标执行待验 |

[运行清单](manifest.json) · [GCC 日志](raw/gcc/test.log) · [Clang 日志](raw/clang/test.log) · [ARM ELF 校验](raw/armhf/readelf.log)

## 复跑

在项目根目录执行并为每次运行指定新目录。标准入口默认读取已发布的 8×8 参考包，`--cc` 可指定本机 C11 编译器。

```powershell
python scripts/verification/run_p3_002_submit_mock.py `
  --output-dir reports/P3-002/submit-registry-replay `
  --build-dir build/tests/submit-registry-replay
```

## 剩余验收

主机模型只保存元数据和引用。测试后端注入终态，用于验证引用与状态规则。Linux 真实 coherent 分配、VMA 引用、定宽 UAPI、内核同步、运行时打包与 HAL 仍由 P3-002 后续交付。三方完成、真实 DMA 停写及板上验收留给 P3-004，P3-002 和 G2 保持未关闭。
