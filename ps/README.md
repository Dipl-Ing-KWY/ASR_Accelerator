# PS 软件开发区

[项目结构与逐子模块文件表](../docs/PROJECT_STRUCTURE.md) · [公共接口](../docs/spec/00_INTERFACE_CONTRACT.md)

| 路径 | 归属和用途 | 验证位置 |
|---|---|---|
| `app/audio/` | M1.S01 Codec/profile；M2.S01～S06 前处理，不在这里增加另一个 Fbank | `tests/ps_only/preprocessing/`、`tests/audio/` |
| `app/runtime/` | M4 应用对象、双 Worker、结果及恢复；应用入口后续放 `app/` | `tests/ps_only/runtime/`、`tests/end_to_end/` |
| `app/serial/`（当前规划） | [M9 串口原型](../docs/spec/09A_PS_SERIAL_PROTOTYPE.md)：有限会话、JSONL、简单控制；PC 工具在 `scripts/host/`；不接管 M4 stream 或 M5 DMA | `tests/ps_only/serial_app/`、`tests/end_to_end/serial_app/`（规划） |
| `app/service/`（后续规划） | [M9 网口服务](../docs/spec/09_PS_APPLICATION_SERVICE.md)：HTTP/WS、持久文本和可靠补传；不作为串口原型前置 | `tests/ps_only/application/`、`tests/end_to_end/app_service/`（规划） |
| `ort_custom_op/` | M3 Reference 数学核心、M4 ORT 注册与同步调用包装 | `tests/ps_only/custom_op/` |
| `pl_hal/` | M5 用户态 job 规划、pack/身份/容量预检及 UAPI 调用 | `tests/dma/mock/`、`tests/dma/board/` |
| `driver/` | M5 Linux 内核 provider、Buffer、executor、completion/recovery、音频 period | `tests/dma/`、`tests/audio/` |
| `driver/dts/` | 目标 Linux 设备树片段与绑定说明；实际节点/IP 参数待审计 | 板上探测及 DMA 集成用例 |
| [include/](include/README.md) | 跨模块公共头与同源生成合同 | ABI/序列化/版本负例 |

构建描述随代码放在所属源码目录，统一调用入口放 `scripts/build/`，输出放 `build/host/` 或 `build/arm/`。Linux staging 的 Kbuild 位于 `ps/driver/Makefile`，用户态 smoke 和内核模块各自记录构建条件。[P3-002 构建与验证](../reports/P3-002/20261124-linux-staging/summary.md)

HAL 不另行直接编程 DMA。运行时不能把用户虚拟地址当 DMA 地址，不能从等待超时推断 Buffer 可复用。具体行为读取 M4/M5 规格。
