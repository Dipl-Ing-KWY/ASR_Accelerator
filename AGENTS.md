# 项目开发约定

适用范围为本项目。用户当前授权及更高层指令优先。

- Git 分支仅使用 `main`、`develop` 和 `release`。日常开发与集成用 `develop`，以 PR 合入 `main`，`release` 指向按发布门签收的交付快照。独立核验可在指定提交的 detached worktree 运行。

- 从 [README](README.md)、[开发计划 §14–15](docs/AGENT_DEVELOPMENT_PLAN.md#14-agent-分工与并行约束)和[目录总表](docs/PROJECT_STRUCTURE.md)领取任务与可写范围。读任务包指定的章节与直接依赖。
- 行为以[总体设计](docs/OVERALL_DESIGN.md)、[公共接口](docs/spec/00_INTERFACE_CONTRACT.md)和对应模块规格为准。根目录的 OVERALL_DESIGN.md 是历史原文，保留。
- [项目配置](.codex/config.toml)定义日常调度与并发，角色文件定义具体模型。按计划触发技术裁决与架构评审。功能与验证分别负责，通常最多两个子 Agent，新增分派由主 Agent 处理。
- 当前开发默认采用 [FAST_DEV（继承 v0.5）](docs/DEVELOPMENT_PLAN_V0.5.md#31-当前验证模式fast_dev所有-v05-任务适用)：各活动任务按变更范围只执行核心功能、相关关键保护和性能筛选，复用已有测试/Golden；不主动展开随机/全边界/长时/全量回归。DEV_DONE 仅表示开发阶段交付，完整 Test ID/Gate 不自动 PASS；未跑测试登记 deferred_tests，集中验证待用户单独安排。设计硬约束、上板安全和正式 release 门不降低。
- 验证先建立独立判据，再对明确快照执行。保留规格与证据版本，按[测试计划](docs/verification/TEST_PLAN.md)记录实际结果。未知参数保留 TBD，合成 profile 标记 deployable=false。
- 未解决的缺陷和风险在本仓库的 GitHub Issues 登记，交接引用对应编号。登记和关闭规则见[开发计划 §14.2](docs/AGENT_DEVELOPMENT_PLAN.md#142-风险与裁定)。
- 固定模型与静态节点白名单。[v0.6 当前任务](docs/DEVELOPMENT_PLAN_V0.6.md) 为独立 matrix profile，V06-01 先冻结新合同；旧 Simple/BTT19/音频路径仍由 M5 独占 DMA 编程、M6 控制本地计算。新 profile 中 M5 独占内存授权/job提交与回收，PL M6 独占其专属 DataMover CMD/STS，不能双重控制。Inference Worker 独占 sherpa stream，Fbank 执行一次。原模型与外部资料保留来源和校验信息，第三方修改用可追溯补丁。
- 源码沿用既有目录和共享文件归属。UAPI 由 M5 维护，集成任务统筹兼容性。M3 同源生成 PS、RTL 与验证常量并记录 hash。源码路径变化同步目录、规格及构建/测试引用。中间产物进 build/，核验包进 artifacts/，证据进 reports/<task_id>/<run_id>/。
