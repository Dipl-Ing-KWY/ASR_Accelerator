# PL 硬件开发区

[项目结构与文件表](../docs/PROJECT_STRUCTURE.md) · [实现规格入口](../docs/spec/implementation/00_IMPLEMENTATION_INDEX.md)

| 路径 | 内容 | 责任 |
|---|---|---|
| [rtl/](rtl/README.md) | 手写 RTL、共享类型及受控生成的合同快照 | M1/M6/M7/M8；集成负责人维护共享边界 |
| `bd/` | 可重建 PS、AXI DMA、HP/GP、时钟/复位与互连的 BD Tcl / 必要源配置 | P3/P4 集成 |
| `ip/` | 可复现 IP 配置（Tcl、需保留的 XCI 等）及版本记录 | 相应模块与集成负责人 |
| `constraints/board/` | 经实际板卡 revision 核对的引脚、电气约束 | 板级集成 |
| `constraints/timing/` | 时钟、generated clock、CDC/RDC 相关时序约束及依据 | 时序/集成 |
| [tb/](tb/README.md) | RTL 单元及子系统仿真、BFM、独立 checker | 验证负责人 |

Vivado 工程、IP output products、综合/实现数据库和仿真工作库生成到 `build/pl/` 或 `build/tests/`；已核验 bitstream 和导出信息进入 `artifacts/bitstreams/<build_id>/`，相关证据保存在 `reports/`。不将整个工具生成工程复制进源码目录。

目标为用户已确认的领航者 XC7Z020 / 1 GB DDR3；实际器件约束、工具版本、时钟与 IP 参数须核对后写入配置。本次没有生成 BD、XDC、IP 或 bitstream。
