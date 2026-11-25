# PS 公共接口

[目录与共享所有权](../../docs/PROJECT_STRUCTURE.md) · [公共接口合同](../../docs/spec/00_INTERFACE_CONTRACT.md)

`asr_uapi.h` 定义 M5 Linux staging 的 QUERY、ALLOC、RELEASE，以及固定提交与丢弃命令。生产 UAPI 的布局、字段范围和兼容性由 TBD-07 冻结。`asr_contract_generated.h` 仍预留给 M3 的合同生成器。[Linux staging 合同](../../docs/spec/implementation/M5_P3_002_LINUX_STAGING.md) · [固定提交合同](../../docs/spec/implementation/M5_P3_002_FIXED_SUBMIT.md)

模块私有头放回对应源码目录；跨模块手写接口才进入本目录，并登记唯一维护方。生成头与 `pl/rtl/common/asr_contract_pkg.sv`、工作表及测试常量绑定同一 profile/hash，不能分别手改数值。受控生成快照可随源码版本保存；构建期检查来源 hash，并通过显式更新步骤刷新。
