# Requirements Traceability

> v0.1 · 2026-11-15 · 171条规范要求；53个实现单元；32项测试；实现/仿真/板测结果均NOT_RUN。

导航：[公共合同](../spec/00_INTERFACE_CONTRACT.md) · [测试执行合同](TEST_PLAN.md) · [审查报告](SPEC_REVIEW_REPORT.md) · [开发计划](../AGENT_DEVELOPMENT_PLAN.md)

## 1. 编号与追踪规则

M00表示公共合同，M01～M08表示模块；FR功能、IF接口、TM时序/并发、NUM数值、ERR错误恢复。旧141个IF-/Mx-编号仅为兼容别名，规范定义改用类型化ID；旧BENCH-001～006继续用于性能合同。本轮补充24条要求。需求正文只在权威Spec定义一次，本表不是第二份规范。

实现列链接到已有子模块卡及未来源码目标，表示责任分配，不表示源码存在。Test列沿用32个test ID，其输入/步骤/Golden/Pass-Fail/环境在TEST_PLAN；一项测试含多个场景和层级，Host PASS不能替代ARM/Board。缺profile/真实数值时保持BLOCKED/NOT_RUN，不以新增编号宣告功能完成。

## 2. Requirement → Implementation → Test

| Requirement / 权威定义 | 旧别名 | 负责实现单元（计划） | Test ID | 当前结果 |
|---|---|---|---|---|
| [M00-FR-001](../spec/00_INTERFACE_CONTRACT.md#m00-fr-001) | `IF-001` | [M1.S01](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s01)、[M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01) | T-ARCH-01 | NOT_RUN |
| [M00-IF-001](../spec/00_INTERFACE_CONTRACT.md#m00-if-001) | `IF-002` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S06](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s06) | T-ARCH-01 | NOT_RUN |
| [M00-FR-002](../spec/00_INTERFACE_CONTRACT.md#m00-fr-002) | `IF-003` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05) | T-ARCH-01 | NOT_RUN |
| [M00-IF-002](../spec/00_INTERFACE_CONTRACT.md#m00-if-002) | `IF-A01` | [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s02)、[M1.S04](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s04)、[M2.S02](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s02) | T-AUDIO-01 | NOT_RUN |
| [M00-IF-003](../spec/00_INTERFACE_CONTRACT.md#m00-if-003) | `IF-A02` | [M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08)、[M2.S01](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s01) | T-PRE-02 | NOT_RUN |
| [M00-IF-004](../spec/00_INTERFACE_CONTRACT.md#m00-if-004) | `IF-A03` | [M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-PRE-02、T-E2E-02 | NOT_RUN |
| [M00-FR-003](../spec/00_INTERFACE_CONTRACT.md#m00-fr-003) | `IF-A04` | [M2.S06](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s06)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-PRE-01 | NOT_RUN |
| [M00-IF-005](../spec/00_INTERFACE_CONTRACT.md#m00-if-005) | `IF-T01` | [M3.S02](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s02)、[M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03)、[M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01) | T-MODEL-01 | NOT_RUN |
| [M00-IF-006](../spec/00_INTERFACE_CONTRACT.md#m00-if-006) | `IF-T02` | [M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s06)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05)、[M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02) | T-MODEL-01 | NOT_RUN |
| [M00-NUM-001](../spec/00_INTERFACE_CONTRACT.md#m00-num-001) | `IF-T03` | [M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03)、[M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-MODEL-01 | NOT_RUN |
| [M00-IF-007](../spec/00_INTERFACE_CONTRACT.md#m00-if-007) | `IF-T04` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s02) | T-MODEL-01、T-E2E-01 | NOT_RUN |
| [M00-IF-008](../spec/00_INTERFACE_CONTRACT.md#m00-if-008) | `IF-J01` | [M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s05)、[M5.S04](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s04) | T-RUNTIME-01 | NOT_RUN |
| [M00-FR-004](../spec/00_INTERFACE_CONTRACT.md#m00-fr-004) | `IF-J02` | [M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s05)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01) | T-DATA-01 | NOT_RUN |
| [M00-IF-009](../spec/00_INTERFACE_CONTRACT.md#m00-if-009) | `IF-J03` | [M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s06)、[M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S06](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s06) | T-DATA-01 | NOT_RUN |
| [M00-FR-005](../spec/00_INTERFACE_CONTRACT.md#m00-fr-005) | `IF-J04` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M5.S04](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s04)、[M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03) | T-DATA-01 | NOT_RUN |
| [M00-IF-010](../spec/00_INTERFACE_CONTRACT.md#m00-if-010) | `IF-M01` | [M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s02)、[M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03) | T-DMA-01 | NOT_RUN |
| [M00-IF-011](../spec/00_INTERFACE_CONTRACT.md#m00-if-011) | `IF-M02` | [M5.S04](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s04)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-01 | NOT_RUN |
| [M00-TM-001](../spec/00_INTERFACE_CONTRACT.md#m00-tm-001) | `IF-M03` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-01 | NOT_RUN |
| [M00-IF-012](../spec/00_INTERFACE_CONTRACT.md#m00-if-012) | `IF-M04` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03) | T-DMA-01 | NOT_RUN |
| [M00-IF-013](../spec/00_INTERFACE_CONTRACT.md#m00-if-013) | `IF-M05` | [M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s02) | T-DMA-01 | NOT_RUN |
| [M00-TM-002](../spec/00_INTERFACE_CONTRACT.md#m00-tm-002) | `IF-C01` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05) | T-INTEG-01 | NOT_RUN |
| [M00-TM-003](../spec/00_INTERFACE_CONTRACT.md#m00-tm-003) | `IF-C02` | [M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-DMA-02、T-INTEG-01 | NOT_RUN |
| [M00-ERR-001](../spec/00_INTERFACE_CONTRACT.md#m00-err-001) | `IF-C03` | [M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-DMA-02、T-INTEG-01 | NOT_RUN |
| [M00-ERR-002](../spec/00_INTERFACE_CONTRACT.md#m00-err-002) | `IF-C04` | [M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-02 | NOT_RUN |
| [M00-TM-004](../spec/00_INTERFACE_CONTRACT.md#m00-tm-004) | `IF-P01` | [M1.S04](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s04)、[M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S06](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s06) | T-AUDIO-01、T-DATA-02 | NOT_RUN |
| [M00-TM-005](../spec/00_INTERFACE_CONTRACT.md#m00-tm-005) | `IF-P02` | [M1.S03](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s03)、[M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-AUDIO-01、T-DATA-02 | NOT_RUN |
| [M00-ERR-003](../spec/00_INTERFACE_CONTRACT.md#m00-err-003) | `IF-P03` | [M1.S03](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s03)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-AUDIO-03 | NOT_RUN |
| [M00-TM-006](../spec/00_INTERFACE_CONTRACT.md#m00-tm-006) | `IF-X01` | [M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-CONTRACT-01 | NOT_RUN |
| [M00-IF-014](../spec/00_INTERFACE_CONTRACT.md#m00-if-014) | `IF-X02` | [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04)、[M7.S04](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-CONTRACT-01 | NOT_RUN |
| [M00-TM-007](../spec/00_INTERFACE_CONTRACT.md#m00-tm-007) | `IF-X03` | [M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-CONTRACT-01 | NOT_RUN |
| [M00-IF-015](../spec/00_INTERFACE_CONTRACT.md#m00-if-015) | `IF-X04` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-CONTRACT-01 | NOT_RUN |
| [M00-TM-008](../spec/00_INTERFACE_CONTRACT.md#m00-tm-008) | `IF-X05` | [M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-CONTRACT-01 | NOT_RUN |
| [M00-IF-016](../spec/00_INTERFACE_CONTRACT.md#m00-if-016) | `IF-X06` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03)、[M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04) | T-CONTRACT-01 | NOT_RUN |
| [M00-FR-006](../spec/00_INTERFACE_CONTRACT.md#m00-fr-006) | `IF-X07` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04)、[M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M8.S03](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s03) | T-CONTRACT-01 | NOT_RUN |
| [M00-IF-201](../spec/00_INTERFACE_CONTRACT.md#m00-if-201) | — | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s02)、[M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04) | T-CONTRACT-01、T-DMA-04、T-PRE-03 | NOT_RUN |
| [M00-IF-202](../spec/00_INTERFACE_CONTRACT.md#m00-if-202) | — | [M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s06)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-MODEL-03、T-RUNTIME-03 | NOT_RUN |
| [M00-IF-203](../spec/00_INTERFACE_CONTRACT.md#m00-if-203) | — | [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-CONTRACT-01、T-AUDIO-04 | NOT_RUN |
| [M00-IF-204](../spec/00_INTERFACE_CONTRACT.md#m00-if-204) | — | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01) | T-CONTRACT-01、T-CTRL-03、T-DATA-03、T-COMPUTE-03 | NOT_RUN |
| [M00-IF-205](../spec/00_INTERFACE_CONTRACT.md#m00-if-205) | — | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07)、[M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01) | T-CONTRACT-01、T-MODEL-03 | NOT_RUN |
| [M00-TM-201](../spec/00_INTERFACE_CONTRACT.md#m00-tm-201) | — | [M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05)、[M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s07)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-PRE-03、T-DMA-04、T-RUNTIME-03 | NOT_RUN |
| [M01-IF-001](../spec/01_AUDIO_CAPTURE.md#m01-if-001) | `M1-001` | [M1.S01](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s01) | T-AUDIO-02 | NOT_RUN |
| [M01-IF-002](../spec/01_AUDIO_CAPTURE.md#m01-if-002) | `M1-002` | [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s02) | T-AUDIO-01 | NOT_RUN |
| [M01-TM-001](../spec/01_AUDIO_CAPTURE.md#m01-tm-001) | `M1-003` | [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s02)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06) | T-AUDIO-01 | NOT_RUN |
| [M01-TM-002](../spec/01_AUDIO_CAPTURE.md#m01-tm-002) | `M1-004` | [M1.S01](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s01)、[M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05) | T-AUDIO-01、T-AUDIO-02 | NOT_RUN |
| [M01-TM-003](../spec/01_AUDIO_CAPTURE.md#m01-tm-003) | `M1-005` | [M1.S03](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s03)、[M1.S04](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s04)、[M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05) | T-AUDIO-01、T-AUDIO-03 | NOT_RUN |
| [M01-ERR-001](../spec/01_AUDIO_CAPTURE.md#m01-err-001) | `M1-006` | [M1.S01](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s01)、[M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06) | T-AUDIO-02、T-AUDIO-03 | NOT_RUN |
| [M01-TM-004](../spec/01_AUDIO_CAPTURE.md#m01-tm-004) | `M1-101` | [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s02) | T-AUDIO-04 | NOT_RUN |
| [M01-TM-005](../spec/01_AUDIO_CAPTURE.md#m01-tm-005) | `M1-102` | [M1.S02](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s02)、[M1.S03](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s03)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06) | T-AUDIO-04 | NOT_RUN |
| [M01-TM-006](../spec/01_AUDIO_CAPTURE.md#m01-tm-006) | `M1-103` | [M1.S04](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s04) | T-AUDIO-04 | NOT_RUN |
| [M01-TM-007](../spec/01_AUDIO_CAPTURE.md#m01-tm-007) | `M1-104` | [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05) | T-AUDIO-04 | NOT_RUN |
| [M01-ERR-002](../spec/01_AUDIO_CAPTURE.md#m01-err-002) | `M1-105` | [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06) | T-AUDIO-04 | NOT_RUN |
| [M01-IF-201](../spec/01_AUDIO_CAPTURE.md#m01-if-201) | — | [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-AUDIO-04、T-CONTRACT-01 | NOT_RUN |
| [M01-ERR-201](../spec/01_AUDIO_CAPTURE.md#m01-err-201) | — | [M1.S05](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s05)、[M1.S06](../spec/implementation/01_AUDIO_CAPTURE_IMPL.md#m1-s06) | T-AUDIO-03、T-AUDIO-04 | NOT_RUN |
| [M02-FR-001](../spec/02_AUDIO_PREPROCESSING.md#m02-fr-001) | `M2-001` | [M2.S01](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s01)、[M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03)、[M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04)、[M2.S06](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s06) | T-PRE-01 | NOT_RUN |
| [M02-NUM-001](../spec/02_AUDIO_PREPROCESSING.md#m02-num-001) | `M2-002` | [M2.S02](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s02) | T-PRE-01 | NOT_RUN |
| [M02-NUM-002](../spec/02_AUDIO_PREPROCESSING.md#m02-num-002) | `M2-003` | [M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03) | T-PRE-01 | NOT_RUN |
| [M02-IF-001](../spec/02_AUDIO_PREPROCESSING.md#m02-if-001) | `M2-004` | [M2.S06](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s06) | T-PRE-01 | NOT_RUN |
| [M02-IF-002](../spec/02_AUDIO_PREPROCESSING.md#m02-if-002) | `M2-005` | [M2.S06](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s06) | T-PRE-01 | NOT_RUN |
| [M02-TM-001](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-001) | `M2-006` | [M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04)、[M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05) | T-PRE-02、T-DMA-03 | NOT_RUN |
| [M02-ERR-001](../spec/02_AUDIO_PREPROCESSING.md#m02-err-001) | `M2-007` | [M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03)、[M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05) | T-PRE-02 | NOT_RUN |
| [M02-TM-002](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-002) | `M2-101` | [M2.S01](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s01) | T-PRE-03 | NOT_RUN |
| [M02-TM-003](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-003) | `M2-102` | [M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03)、[M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04) | T-PRE-03 | NOT_RUN |
| [M02-TM-004](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-004) | `M2-103` | [M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05) | T-PRE-03 | NOT_RUN |
| [M02-TM-005](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-005) | `M2-104` | [M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03)、[M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05) | T-PRE-03 | NOT_RUN |
| [M02-FR-002](../spec/02_AUDIO_PREPROCESSING.md#m02-fr-002) | `M2-105` | [M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05) | T-PRE-03 | NOT_RUN |
| [M02-IF-201](../spec/02_AUDIO_PREPROCESSING.md#m02-if-201) | — | [M2.S01](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s01)、[M2.S02](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s02)、[M2.S03](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s03)、[M2.S04](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s04) | T-PRE-01、T-PRE-03 | NOT_RUN |
| [M02-TM-201](../spec/02_AUDIO_PREPROCESSING.md#m02-tm-201) | — | [M2.S05](../spec/implementation/02_AUDIO_PREPROCESSING_IMPL.md#m2-s05)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-PRE-03、T-RUNTIME-03 | NOT_RUN |
| [M03-IF-001](../spec/03_MODEL_PREPARATION.md#m03-if-001) | `M3-001` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07) | T-MODEL-01 | NOT_RUN |
| [M03-FR-001](../spec/03_MODEL_PREPARATION.md#m03-fr-001) | `M3-002` | [M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03) | T-MODEL-01 | NOT_RUN |
| [M03-IF-002](../spec/03_MODEL_PREPARATION.md#m03-if-002) | `M3-003` | [M3.S02](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s02)、[M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03) | T-MODEL-01 | NOT_RUN |
| [M03-NUM-001](../spec/03_MODEL_PREPARATION.md#m03-num-001) | `M3-004` | [M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03)、[M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s04) | T-MODEL-01、T-COMPUTE-01 | NOT_RUN |
| [M03-IF-003](../spec/03_MODEL_PREPARATION.md#m03-if-003) | `M3-005` | [M3.S02](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s02)、[M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s05) | T-MODEL-01 | NOT_RUN |
| [M03-IF-004](../spec/03_MODEL_PREPARATION.md#m03-if-004) | `M3-006` | [M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s05)、[M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s06) | T-MODEL-02 | NOT_RUN |
| [M03-IF-005](../spec/03_MODEL_PREPARATION.md#m03-if-005) | `M3-007` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07) | T-MODEL-02 | NOT_RUN |
| [M03-FR-002](../spec/03_MODEL_PREPARATION.md#m03-fr-002) | `M3-008` | [M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s04) | T-MODEL-02、T-E2E-01 | NOT_RUN |
| [M03-FR-003](../spec/03_MODEL_PREPARATION.md#m03-fr-003) | `M3-101` | [M3.S01](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s01)、[M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07) | T-MODEL-03 | NOT_RUN |
| [M03-NUM-002](../spec/03_MODEL_PREPARATION.md#m03-num-002) | `M3-102` | [M3.S05](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s05) | T-MODEL-03 | NOT_RUN |
| [M03-IF-006](../spec/03_MODEL_PREPARATION.md#m03-if-006) | `M3-103` | [M3.S06](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s06) | T-MODEL-03 | NOT_RUN |
| [M03-IF-007](../spec/03_MODEL_PREPARATION.md#m03-if-007) | `M3-104` | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07) | T-MODEL-03 | NOT_RUN |
| [M03-TM-001](../spec/03_MODEL_PREPARATION.md#m03-tm-001) | `M3-105` | [M3.S02](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s02)、[M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s04) | T-MODEL-03 | NOT_RUN |
| [M03-NUM-201](../spec/03_MODEL_PREPARATION.md#m03-num-201) | — | [M3.S03](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s03)、[M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s04) | T-MODEL-01、T-COMPUTE-01 | NOT_RUN |
| [M03-IF-201](../spec/03_MODEL_PREPARATION.md#m03-if-201) | — | [M3.S07](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s07) | T-MODEL-03 | NOT_RUN |
| [M04-FR-001](../spec/04_ASR_RUNTIME.md#m04-fr-001) | `M4-001` | [M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s07) | T-RUNTIME-01 | NOT_RUN |
| [M04-IF-001](../spec/04_ASR_RUNTIME.md#m04-if-001) | `M4-002` | [M4.S02](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s02)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-01 | NOT_RUN |
| [M04-TM-001](../spec/04_ASR_RUNTIME.md#m04-tm-001) | `M4-003` | [M4.S02](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s02)、[M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s07) | T-RUNTIME-01、T-E2E-02 | NOT_RUN |
| [M04-TM-002](../spec/04_ASR_RUNTIME.md#m04-tm-002) | `M4-004` | [M4.S03](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s03)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-RUNTIME-02、T-E2E-02 | NOT_RUN |
| [M04-TM-003](../spec/04_ASR_RUNTIME.md#m04-tm-003) | `M4-005` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-02、T-E2E-02 | NOT_RUN |
| [M04-FR-002](../spec/04_ASR_RUNTIME.md#m04-fr-002) | `M4-006` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-RUNTIME-02、T-E2E-01 | NOT_RUN |
| [M04-ERR-001](../spec/04_ASR_RUNTIME.md#m04-err-001) | `M4-007` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-RUNTIME-02、T-E2E-01 | NOT_RUN |
| [M04-IF-002](../spec/04_ASR_RUNTIME.md#m04-if-002) | `M4-008` | [M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-01 | NOT_RUN |
| [M04-IF-003](../spec/04_ASR_RUNTIME.md#m04-if-003) | `M4-009` | [M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-01 | NOT_RUN |
| [M04-TM-004](../spec/04_ASR_RUNTIME.md#m04-tm-004) | `M4-101` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-RUNTIME-03 | NOT_RUN |
| [M04-TM-005](../spec/04_ASR_RUNTIME.md#m04-tm-005) | `M4-102` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04) | T-RUNTIME-03 | NOT_RUN |
| [M04-TM-006](../spec/04_ASR_RUNTIME.md#m04-tm-006) | `M4-103` | [M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-03 | NOT_RUN |
| [M04-TM-007](../spec/04_ASR_RUNTIME.md#m04-tm-007) | `M4-104` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s07) | T-RUNTIME-03 | NOT_RUN |
| [M04-FR-003](../spec/04_ASR_RUNTIME.md#m04-fr-003) | `M4-105` | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-RUNTIME-03 | NOT_RUN |
| [M04-TM-201](../spec/04_ASR_RUNTIME.md#m04-tm-201) | — | [M4.S02](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s02)、[M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05) | T-RUNTIME-03 | NOT_RUN |
| [M04-TM-202](../spec/04_ASR_RUNTIME.md#m04-tm-202) | — | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-RUNTIME-02、T-RUNTIME-03 | NOT_RUN |
| [M04-ERR-201](../spec/04_ASR_RUNTIME.md#m04-err-201) | — | [M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05)、[M4.S07](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s07) | T-RUNTIME-03 | NOT_RUN |
| [M05-FR-001](../spec/05_SHARED_MEMORY_DMA.md#m05-fr-001) | `M5-001` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05) | T-DMA-01 | NOT_RUN |
| [M05-IF-001](../spec/05_SHARED_MEMORY_DMA.md#m05-if-001) | `M5-002` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03) | T-DMA-01 | NOT_RUN |
| [M05-FR-002](../spec/05_SHARED_MEMORY_DMA.md#m05-fr-002) | `M5-003` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S04](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s04) | T-DMA-01 | NOT_RUN |
| [M05-TM-001](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-001) | `M5-004` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06) | T-DMA-01 | NOT_RUN |
| [M05-IF-002](../spec/05_SHARED_MEMORY_DMA.md#m05-if-002) | `M5-005` | [M5.S02](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s02) | T-DMA-01 | NOT_RUN |
| [M05-TM-002](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-002) | `M5-006` | [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06) | T-DMA-01、T-INTEG-01 | NOT_RUN |
| [M05-TM-003](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-003) | `M5-007` | [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-01 | NOT_RUN |
| [M05-TM-004](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-004) | `M5-008` | [M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-DMA-03 | NOT_RUN |
| [M05-ERR-001](../spec/05_SHARED_MEMORY_DMA.md#m05-err-001) | `M5-009` | [M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-DMA-02、T-DMA-03 | NOT_RUN |
| [M05-ERR-002](../spec/05_SHARED_MEMORY_DMA.md#m05-err-002) | `M5-010` | [M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-02、T-E2E-02 | NOT_RUN |
| [M05-TM-005](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-005) | `M5-101` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-04 | NOT_RUN |
| [M05-TM-006](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-006) | `M5-102` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05) | T-DMA-04 | NOT_RUN |
| [M05-TM-007](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-007) | `M5-103` | [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06) | T-DMA-04 | NOT_RUN |
| [M05-TM-008](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-008) | `M5-104` | [M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-04 | NOT_RUN |
| [M05-TM-009](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-009) | `M5-105` | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-DMA-04 | NOT_RUN |
| [M05-FR-003](../spec/05_SHARED_MEMORY_DMA.md#m05-fr-003) | `M5-106` | [M5.S01](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s01)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07)、[M5.S08](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) | T-DMA-04 | NOT_RUN |
| [M05-IF-201](../spec/05_SHARED_MEMORY_DMA.md#m05-if-201) | — | [M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05) | T-DMA-02、T-DMA-04 | NOT_RUN |
| [M05-TM-201](../spec/05_SHARED_MEMORY_DMA.md#m05-tm-201) | — | [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M5.S06](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s06)、[M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-04 | NOT_RUN |
| [M05-ERR-201](../spec/05_SHARED_MEMORY_DMA.md#m05-err-201) | — | [M5.S07](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s07) | T-DMA-04 | NOT_RUN |
| [M06-FR-001](../spec/06_ACCELERATOR_CONTROL.md#m06-fr-001) | `M6-001` | [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-ARCH-01 | NOT_RUN |
| [M06-IF-001](../spec/06_ACCELERATOR_CONTROL.md#m06-if-001) | `M6-002` | [M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M6.S02](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s02) | T-CTRL-01 | NOT_RUN |
| [M06-IF-002](../spec/06_ACCELERATOR_CONTROL.md#m06-if-002) | `M6-003` | [M6.S02](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s02)、[M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05) | T-CTRL-01、T-CTRL-02 | NOT_RUN |
| [M06-TM-001](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-001) | `M6-004` | [M6.S03](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s03)、[M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-CTRL-01 | NOT_RUN |
| [M06-TM-002](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-002) | `M6-005` | [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-CTRL-02、T-INTEG-01 | NOT_RUN |
| [M06-ERR-001](../spec/06_ACCELERATOR_CONTROL.md#m06-err-001) | `M6-006` | [M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05) | T-CTRL-02 | NOT_RUN |
| [M06-ERR-002](../spec/06_ACCELERATOR_CONTROL.md#m06-err-002) | `M6-007` | [M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05) | T-CTRL-02 | NOT_RUN |
| [M06-TM-003](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-003) | `M6-101` | [M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M6.S02](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s02) | T-CTRL-03 | NOT_RUN |
| [M06-TM-004](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-004) | `M6-102` | [M6.S03](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s03)、[M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-CTRL-03 | NOT_RUN |
| [M06-ERR-003](../spec/06_ACCELERATOR_CONTROL.md#m06-err-003) | `M6-103` | [M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05) | T-CTRL-03 | NOT_RUN |
| [M06-TM-005](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-005) | `M6-104` | [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04)、[M6.S05](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s05) | T-CTRL-03 | NOT_RUN |
| [M06-TM-006](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-006) | `M6-105` | [M6.S06](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s06) | T-CTRL-03 | NOT_RUN |
| [M06-TM-007](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-007) | `M6-106` | [M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04)、[M6.S06](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s06) | T-CTRL-03 | NOT_RUN |
| [M06-IF-201](../spec/06_ACCELERATOR_CONTROL.md#m06-if-201) | — | [M6.S01](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s01)、[M6.S02](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s02) | T-CTRL-03 | NOT_RUN |
| [M06-TM-201](../spec/06_ACCELERATOR_CONTROL.md#m06-tm-201) | — | [M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M6.S04](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s04) | T-CTRL-03、T-INTEG-01 | NOT_RUN |
| [M07-FR-001](../spec/07_DATAFLOW_BUFFER.md#m07-fr-001) | `M7-001` | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01) | T-DATA-01 | NOT_RUN |
| [M07-IF-001](../spec/07_DATAFLOW_BUFFER.md#m07-if-001) | `M7-002` | [M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02) | T-DATA-01 | NOT_RUN |
| [M07-ERR-001](../spec/07_DATAFLOW_BUFFER.md#m07-err-001) | `M7-003` | [M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-DATA-01、T-DATA-02 | NOT_RUN |
| [M07-NUM-001](../spec/07_DATAFLOW_BUFFER.md#m07-num-001) | `M7-004` | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01) | T-DATA-01 | NOT_RUN |
| [M07-TM-001](../spec/07_DATAFLOW_BUFFER.md#m07-tm-001) | `M7-005` | [M7.S04](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04) | T-DATA-01、T-COMPUTE-02 | NOT_RUN |
| [M07-FR-002](../spec/07_DATAFLOW_BUFFER.md#m07-fr-002) | `M7-006` | [M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03) | T-DATA-01 | NOT_RUN |
| [M07-NUM-002](../spec/07_DATAFLOW_BUFFER.md#m07-num-002) | `M7-007` | [M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S04](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04) | T-DATA-01 | NOT_RUN |
| [M07-TM-002](../spec/07_DATAFLOW_BUFFER.md#m07-tm-002) | `M7-008` | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M7.S06](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s06)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-DATA-02、T-INTEG-01 | NOT_RUN |
| [M07-IF-002](../spec/07_DATAFLOW_BUFFER.md#m07-if-002) | `M7-101` | [M7.S02](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s02)、[M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03) | T-DATA-03 | NOT_RUN |
| [M07-TM-003](../spec/07_DATAFLOW_BUFFER.md#m07-tm-003) | `M7-102` | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01) | T-DATA-03 | NOT_RUN |
| [M07-TM-004](../spec/07_DATAFLOW_BUFFER.md#m07-tm-004) | `M7-103` | [M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03)、[M7.S04](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04) | T-DATA-03 | NOT_RUN |
| [M07-TM-005](../spec/07_DATAFLOW_BUFFER.md#m07-tm-005) | `M7-104` | [M7.S05](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s05) | T-DATA-03 | NOT_RUN |
| [M07-TM-006](../spec/07_DATAFLOW_BUFFER.md#m07-tm-006) | `M7-105` | [M7.S06](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s06)、[M7.S07](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s07) | T-DATA-03 | NOT_RUN |
| [M07-FR-003](../spec/07_DATAFLOW_BUFFER.md#m07-fr-003) | `M7-106` | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M7.S04](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04)、[M7.S05](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s05) | T-DATA-03 | NOT_RUN |
| [M07-TM-201](../spec/07_DATAFLOW_BUFFER.md#m07-tm-201) | — | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M7.S05](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s05) | T-DATA-03 | NOT_RUN |
| [M07-IF-201](../spec/07_DATAFLOW_BUFFER.md#m07-if-201) | — | [M7.S01](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s01)、[M7.S03](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s03) | T-DATA-01、T-DATA-03 | NOT_RUN |
| [M08-IF-001](../spec/08_COMPUTE_ENGINE.md#m08-if-001) | `M8-001` | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-01 | NOT_RUN |
| [M08-NUM-001](../spec/08_COMPUTE_ENGINE.md#m08-num-001) | `M8-002` | [M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04)、[M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-01 | NOT_RUN |
| [M08-NUM-002](../spec/08_COMPUTE_ENGINE.md#m08-num-002) | `M8-003` | [M8.S02](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s02)、[M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04) | T-COMPUTE-01 | NOT_RUN |
| [M08-NUM-003](../spec/08_COMPUTE_ENGINE.md#m08-num-003) | `M8-004` | [M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04) | T-COMPUTE-01 | NOT_RUN |
| [M08-NUM-004](../spec/08_COMPUTE_ENGINE.md#m08-num-004) | `M8-005` | [M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-01 | NOT_RUN |
| [M08-NUM-005](../spec/08_COMPUTE_ENGINE.md#m08-num-005) | `M8-006` | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-01 | NOT_RUN |
| [M08-TM-001](../spec/08_COMPUTE_ENGINE.md#m08-tm-001) | `M8-007` | [M8.S02](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s02)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-COMPUTE-02 | NOT_RUN |
| [M08-ERR-001](../spec/08_COMPUTE_ENGINE.md#m08-err-001) | `M8-008` | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S03](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s03)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-COMPUTE-02 | NOT_RUN |
| [M08-TM-002](../spec/08_COMPUTE_ENGINE.md#m08-tm-002) | `M8-101` | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01) | T-COMPUTE-03 | NOT_RUN |
| [M08-NUM-006](../spec/08_COMPUTE_ENGINE.md#m08-num-006) | `M8-102` | [M8.S02](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s02)、[M8.S03](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s03)、[M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04) | T-COMPUTE-03 | NOT_RUN |
| [M08-NUM-007](../spec/08_COMPUTE_ENGINE.md#m08-num-007) | `M8-103` | [M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-03 | NOT_RUN |
| [M08-TM-003](../spec/08_COMPUTE_ENGINE.md#m08-tm-003) | `M8-104` | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-COMPUTE-03 | NOT_RUN |
| [M08-TM-004](../spec/08_COMPUTE_ENGINE.md#m08-tm-004) | `M8-105` | [M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-COMPUTE-03 | NOT_RUN |
| [M08-FR-001](../spec/08_COMPUTE_ENGINE.md#m08-fr-001) | `M8-106` | [M8.S03](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s03)、[M8.S06](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s06) | T-COMPUTE-03 | NOT_RUN |
| [M08-NUM-201](../spec/08_COMPUTE_ENGINE.md#m08-num-201) | — | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04)、[M8.S05](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s05) | T-COMPUTE-01、T-MODEL-03 | NOT_RUN |
| [M08-IF-201](../spec/08_COMPUTE_ENGINE.md#m08-if-201) | — | [M8.S01](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s01)、[M8.S02](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s02) | T-COMPUTE-03、T-DATA-03 | NOT_RUN |
| [BENCH-001](PERFORMANCE_BENCHMARK.md#bench-001) | — | [M4.S01](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s01)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-PERF-01 | NOT_RUN |
| [BENCH-002](PERFORMANCE_BENCHMARK.md#bench-002) | — | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-PERF-01 | NOT_RUN |
| [BENCH-003](PERFORMANCE_BENCHMARK.md#bench-003) | — | [M4.S04](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s04)、[M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-PERF-01 | NOT_RUN |
| [BENCH-004](PERFORMANCE_BENCHMARK.md#bench-004) | — | [M4.S05](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s05)、[M5.S05](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)、[M6.S06](../spec/implementation/06_ACCELERATOR_CONTROL_IMPL.md#m6-s06) | T-PERF-01 | NOT_RUN |
| [BENCH-005](PERFORMANCE_BENCHMARK.md#bench-005) | — | [M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06)、[M5.S03](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s03)、[M8.S04](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md#m8-s04) | T-PERF-01 | NOT_RUN |
| [BENCH-006](PERFORMANCE_BENCHMARK.md#bench-006) | — | [M3.S04](../spec/implementation/03_MODEL_PREPARATION_IMPL.md#m3-s04)、[M4.S06](../spec/implementation/04_ASR_RUNTIME_IMPL.md#m4-s06) | T-PERF-01 | NOT_RUN |

## 3. 交接与变更

变更要求时先修改权威定义，再更新本表/测试场景/生成schema和受影响子模块。新增ID不复用已删除ID；删除时保留撤销记录和替代ID。兼容别名不再新增需求，代码/报告使用canonical ID。

验收记录至少保存requirement_id、test/scenario、profile_hash、实现revision、环境/命令、输入hash、oracle版本、预期/实际、原始trace和状态。物理ABI/模型数值/时钟/容量未冻结时，报告写明阻塞范围；各Gap修订不能当作硬件证据。

## 4. M9 应用服务增量追踪（2026-11-26）

新增30条M09规范要求、8个M9计划单元、15项T-APP测试；旧版171条/53单元/32测试是历史基线，本节单独增量登记。行为正文只在[M9规格](../spec/09_PS_APPLICATION_SERVICE.md)定义，测试详细步骤只在其§13定义。目录、任务与APP Gate同见该规格；全部实现/运行验收初态NOT_RUN。

| Requirement / 权威定义 | 负责单元（计划） | Test ID | 当前结果 |
|---|---|---|---|
| [M09-FR-001](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-001) | M9.S01、M9.S03 | T-APP-12、T-APP-15 | NOT_RUN |
| [M09-FR-002](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-002) | M9.S02 | T-APP-02、T-APP-12 | NOT_RUN |
| [M09-IF-001](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-001) | M9.S03、M9.S04 | T-APP-03、T-APP-04、T-APP-15 | NOT_RUN |
| [M09-TM-001](../spec/09_PS_APPLICATION_SERVICE.md#m09-tm-001) | M9.S02 | T-APP-02、T-APP-04 | NOT_RUN |
| [M09-TM-002](../spec/09_PS_APPLICATION_SERVICE.md#m09-tm-002) | M9.S02、M9.S03 | T-APP-04、T-APP-12 | NOT_RUN |
| [M09-TM-003](../spec/09_PS_APPLICATION_SERVICE.md#m09-tm-003) | M9.S02、M9.S03 | T-APP-05 | NOT_RUN |
| [M09-TM-004](../spec/09_PS_APPLICATION_SERVICE.md#m09-tm-004) | M9.S01、M9.S02、M9.S03 | T-APP-04、T-APP-05、T-APP-13 | NOT_RUN |
| [M09-IF-002](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-002) | M9.S04 | T-APP-01 | NOT_RUN |
| [M09-IF-003](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-003) | M9.S04 | T-APP-01、T-APP-03 | NOT_RUN |
| [M09-FR-003](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-003) | M9.S04 | T-APP-03、T-APP-15 | NOT_RUN |
| [M09-FR-004](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-004) | M9.S02、M9.S04、M9.S05 | T-APP-03、T-APP-05、T-APP-06、T-APP-12 | NOT_RUN |
| [M09-IF-004](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-004) | M9.S06 | T-APP-01、T-APP-02、T-APP-14 | NOT_RUN |
| [M09-IF-005](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-005) | M9.S02、M9.S05、M9.S06 | T-APP-02、T-APP-14 | NOT_RUN |
| [M09-IF-006](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-006) | M9.S06 | T-APP-01、T-APP-07、T-APP-08 | NOT_RUN |
| [M09-IF-007](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-007) | M9.S05、M9.S06 | T-APP-07 | NOT_RUN |
| [M09-IF-008](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-008) | M9.S05、M9.S06 | T-APP-07、T-APP-08 | NOT_RUN |
| [M09-FR-005](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-005) | M9.S05 | T-APP-06、T-APP-09 | NOT_RUN |
| [M09-ERR-004](../spec/09_PS_APPLICATION_SERVICE.md#m09-err-004) | M9.S01、M9.S02、M9.S05 | T-APP-06、T-APP-09 | NOT_RUN |
| [M09-ERR-001](../spec/09_PS_APPLICATION_SERVICE.md#m09-err-001) | M9.S01、M9.S03、M9.S05 | T-APP-06、T-APP-11 | NOT_RUN |
| [M09-IF-009](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-009) | M9.S05、M9.S06 | T-APP-06、T-APP-07、T-APP-13 | NOT_RUN |
| [M09-ERR-002](../spec/09_PS_APPLICATION_SERVICE.md#m09-err-002) | M9.S02、M9.S05 | T-APP-09 | NOT_RUN |
| [M09-TM-005](../spec/09_PS_APPLICATION_SERVICE.md#m09-tm-005) | M9.S02、M9.S03、M9.S04、M9.S05、M9.S06 | T-APP-05、T-APP-08、T-APP-13 | NOT_RUN |
| [M09-NUM-001](../spec/09_PS_APPLICATION_SERVICE.md#m09-num-001) | M9.S04、M9.S05、M9.S06、M9.S07 | T-APP-01、T-APP-08、T-APP-09、T-APP-13 | NOT_RUN |
| [M09-IF-010](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-010) | M9.S01、M9.S07 | T-APP-11、T-APP-13、T-APP-14 | NOT_RUN |
| [M09-FR-006](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-006) | M9.S01 | T-APP-11、T-APP-14 | NOT_RUN |
| [M09-ERR-003](../spec/09_PS_APPLICATION_SERVICE.md#m09-err-003) | M9.S01、M9.S06 | T-APP-08、T-APP-14 | NOT_RUN |
| [M09-IF-011](../spec/09_PS_APPLICATION_SERVICE.md#m09-if-011) | M9.S08 | T-APP-07、T-APP-10、T-APP-12 | NOT_RUN |
| [M09-FR-007](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-007) | M9.S08 | T-APP-10 | NOT_RUN |
| [M09-NUM-002](../spec/09_PS_APPLICATION_SERVICE.md#m09-num-002) | M9.S07 | T-APP-13 | NOT_RUN |
| [M09-FR-008](../spec/09_PS_APPLICATION_SERVICE.md#m09-fr-008) | M9.S01、M9.S03、M9.S08 | T-APP-15 | NOT_RUN |

## 5. 当前串口原型增量追踪（2026-11-27）

[M9 串口原型](../spec/09A_PS_SERIAL_PROTOTYPE.md) 为当前优先 profile，新增 8 条要求和 6 项 T-SER 用例。前节 M09/T-APP 为后续网口合同，延期保留；不把未实现网络服务列为串口阻塞。所有运行结果 NOT_RUN，表中 Task 表示规划实施归属。

| Requirement | Task / 实施归属 | Test | 状态 |
|---|---|---|---|
| [M09S-FR-001](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-fr-001) | P8-S01/02，PC 与 PS 包装 | T-SER-01/03/04 | NOT_RUN |
| [M09S-IF-001](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-if-001) | P8-S04，平台与集成 | T-SER-01/06 | NOT_RUN |
| [M09S-IF-002](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-if-002) | P8-S01/02，收发与分帧 | T-SER-02 | NOT_RUN |
| [M09S-IF-003](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-if-003) | P8-S02/03，控制与 UI | T-SER-03 | NOT_RUN |
| [M09S-TM-001](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-tm-001) | P8-S02/04，有限会话与 owner 衔接 | T-SER-04/06 | NOT_RUN |
| [M09S-NUM-001](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-num-001) | P8-S02/03，有界收发 | T-SER-02/04/05 | NOT_RUN |
| [M09S-ERR-001](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-err-001) | P8-S02/03/04，断线与状态恢复 | T-SER-03/06 | NOT_RUN |
| [M09S-FR-002](../spec/09A_PS_SERIAL_PROTOTYPE.md#m09s-fr-002) | P8-S01/03，PC 与总结 | T-SER-01/05 | NOT_RUN |


## 6. 中文 TTS 增量追踪（2026-11-27）

本轮新增 **66 条**需求：公共边界 4 条、M9B 模式控制 20 条、M10 TTS 22 条、M11 播放 20 条；对应 20 项执行合同（T-TTS-01～06、T-PLAY-01～06、T-SWITCH-01～08）。以下逐条给出实施单元、任务与测试，全部运行状态 NOT_RUN。Spec 文档审阅不改变实现/测试状态，也不覆盖原 ASR 或串口记录。

实施单元定义分别在 [M9B §2](../spec/09B_SPEECH_MODE_CONTROL.md#2-模块所有权与实施单元)、[M10 §8](../spec/10_TTS_RUNTIME.md#8-任务交付与开放项)、[M11 §2](../spec/11_AUDIO_PLAYBACK.md#2-实施单元与顺序)，任务详见 [P9 计划](../TTS_DEVELOPMENT_PLAN.md)。表中的 M11.S04 包含由 M5 原 owner 负责的 TX HAL/driver/UAPI，M9.V02 包含 M4 原 owner 的 ASR 生命周期适配，不能据此转移所有权。

T-TTS-04/06 按子项分层取证：T02 只签 ARM32 引擎/ABI/资源与局部 PCM 容量；完整 M9 生命周期、真实发送 ACK 和播放协同由 T05/T07 补齐。局部 PASS 不等于整项通过。可选 T08 只有在 T07 功能 Gate 后按影响重跑相应测试，不属于首版必做任务。

| Requirement | 实施单元 / 原 owner 协作 | Task | Test | 状态 |
|---|---|---|---|---|
| [M00-IF-301](../spec/00_INTERFACE_CONTRACT.md#m00-if-301) | M9.V01、M10.S03、M10.S05、M11.S03 | P9-T01、P9-T04、P9-T05 | T-TTS-03、T-TTS-05、T-PLAY-01、T-SWITCH-03 | NOT_RUN |
| [M00-TM-301](../spec/00_INTERFACE_CONTRACT.md#m00-tm-301) | M9.V01、M9.V02、M10.S04 | P9-T02、P9-T05、P9-T07 | T-TTS-04、T-SWITCH-01 | NOT_RUN |
| [M00-TM-302](../spec/00_INTERFACE_CONTRACT.md#m00-tm-302) | M9.V01、M9.V02、M11.S03、M11.S04、M11.S05 | P9-T04、P9-T05、P9-T07 | T-PLAY-05、T-SWITCH-02、T-SWITCH-04 | NOT_RUN |
| [M00-IF-302](../spec/00_INTERFACE_CONTRACT.md#m00-if-302) | M11.S01、M11.S04、M11.S05 | P9-T03、P9-T04 | T-PLAY-02、T-PLAY-03、T-PLAY-04 | NOT_RUN |
| [M09V-FR-001](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-fr-001) | M9.V01、M9.V02 | P9-T05、P9-T07 | T-SWITCH-01、T-SWITCH-06 | NOT_RUN |
| [M09V-FR-002](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-fr-002) | M9.V01、M9.V02、M10.S04 | P9-T02、P9-T05、P9-T07 | T-TTS-04、T-SWITCH-01、T-SWITCH-07 | NOT_RUN |
| [M09V-IF-001](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-if-001) | M9.V01、M9.V02、M10.S04、M11.S03 | P9-T05 | T-SWITCH-01、T-SWITCH-04 | NOT_RUN |
| [M09V-IF-002](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-if-002) | M9.V01、M9.V03 | P9-T05、P9-T06 | T-SWITCH-03、T-SWITCH-05 | NOT_RUN |
| [M09V-NUM-001](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-num-001) | M9.V01、M9.V03 | P9-T05、P9-T06 | T-TTS-06、T-SWITCH-03、T-SWITCH-05 | NOT_RUN |
| [M09V-TM-001](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-tm-001) | M9.V01、M9.V02、M10.S04 | P9-T02、P9-T05、P9-T07 | T-TTS-04、T-SWITCH-01、T-SWITCH-04 | NOT_RUN |
| [M09V-TM-002](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-tm-002) | M9.V01、M10.S04、M11.S03 | P9-T05 | T-TTS-05、T-SWITCH-03 | NOT_RUN |
| [M09V-TM-003](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-tm-003) | M9.V02 | P9-T05、P9-T07 | T-SWITCH-02、T-SWITCH-06 | NOT_RUN |
| [M09V-TM-004](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-tm-004) | M9.V01、M9.V02 | P9-T05、P9-T07 | T-SWITCH-02、T-SWITCH-04 | NOT_RUN |
| [M09V-TM-005](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-tm-005) | M9.V01、M9.V02、M11.S03 | P9-T05、P9-T07 | T-SWITCH-04、T-SWITCH-06 | NOT_RUN |
| [M09V-ERR-001](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-err-001) | M9.V01、M10.S04、M11.S03 | P9-T05、P9-T07 | T-TTS-05、T-SWITCH-03 | NOT_RUN |
| [M09V-ERR-002](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-err-002) | M9.V01、M11.S03、M11.S04 | P9-T05、P9-T07 | T-SWITCH-04、T-SWITCH-08 | NOT_RUN |
| [M09V-ERR-003](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-err-003) | M9.V01、M9.V02、M11.S04 | P9-T05、P9-T07 | T-SWITCH-04、T-SWITCH-08 | NOT_RUN |
| [M09V-ERR-004](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-err-004) | M9.V03 | P9-T06、P9-T07 | T-SWITCH-05、T-SWITCH-08 | NOT_RUN |
| [M09V-IF-003](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-if-003) | M9.V03 | P9-T06、P9-T07 | T-SWITCH-05、T-SWITCH-08 | NOT_RUN |
| [M09V-IF-004](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-if-004) | M9.V03 | P9-T06 | T-SWITCH-05 | NOT_RUN |
| [M09V-IF-005](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-if-005) | M9.V01、M9.V03、M11.S03 | P9-T05、P9-T06、P9-T07 | T-SWITCH-03、T-SWITCH-05 | NOT_RUN |
| [M09V-NUM-002](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-num-002) | M9.V03 | P9-T06 | T-SWITCH-05、T-SWITCH-08 | NOT_RUN |
| [M09V-FR-003](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-fr-003) | M9.V03 | P9-T06、P9-T07 | T-SWITCH-05、T-SWITCH-06、T-SWITCH-08 | NOT_RUN |
| [M09V-NUM-003](../spec/09B_SPEECH_MODE_CONTROL.md#m09v-num-003) | M9.V01、M9.V04、M11.S06 | P9-T02、P9-T07 | T-SWITCH-06、T-SWITCH-07 | NOT_RUN |
| [M10-FR-001](../spec/10_TTS_RUNTIME.md#m10-fr-001) | M10.S03 | P9-T01 | T-TTS-01、T-TTS-03 | NOT_RUN |
| [M10-IF-001](../spec/10_TTS_RUNTIME.md#m10-if-001) | M10.S01 | P9-T01 | T-TTS-01 | NOT_RUN |
| [M10-IF-002](../spec/10_TTS_RUNTIME.md#m10-if-002) | M10.S02 | P9-T01 | T-TTS-02 | NOT_RUN |
| [M10-IF-003](../spec/10_TTS_RUNTIME.md#m10-if-003) | M10.S02 | P9-T01、P9-T02 | T-TTS-02、T-TTS-03 | NOT_RUN |
| [M10-IF-004](../spec/10_TTS_RUNTIME.md#m10-if-004) | M10.S03、M10.S05 | P9-T01 | T-TTS-03 | NOT_RUN |
| [M10-IF-005](../spec/10_TTS_RUNTIME.md#m10-if-005) | M10.S03 | P9-T01、P9-T05 | T-TTS-03、T-TTS-05 | NOT_RUN |
| [M10-FR-002](../spec/10_TTS_RUNTIME.md#m10-fr-002) | M10.S02、M10.S03 | P9-T01、P9-T05 | T-TTS-03、T-TTS-05 | NOT_RUN |
| [M10-FR-003](../spec/10_TTS_RUNTIME.md#m10-fr-003) | M10.S04、M9.V01 | P9-T02、P9-T05、P9-T07 | T-TTS-04、T-SWITCH-01 | NOT_RUN |
| [M10-IF-006](../spec/10_TTS_RUNTIME.md#m10-if-006) | M10.S02、M10.S04 | P9-T01、P9-T05 | T-TTS-02、T-TTS-05 | NOT_RUN |
| [M10-IF-007](../spec/10_TTS_RUNTIME.md#m10-if-007) | M10.S04 | P9-T05 | T-TTS-05 | NOT_RUN |
| [M10-IF-008](../spec/10_TTS_RUNTIME.md#m10-if-008) | M10.S02、M10.S04、M9.V01、M11.S03 | P9-T01、P9-T05 | T-TTS-02、T-TTS-05、T-TTS-06、T-SWITCH-03 | NOT_RUN |
| [M10-TM-001](../spec/10_TTS_RUNTIME.md#m10-tm-001) | M10.S04、M9.V01 | P9-T02、P9-T05、P9-T07 | T-TTS-04、T-TTS-06、T-SWITCH-01 | NOT_RUN |
| [M10-TM-002](../spec/10_TTS_RUNTIME.md#m10-tm-002) | M10.S04、M9.V01 | P9-T05 | T-TTS-05、T-TTS-06 | NOT_RUN |
| [M10-TM-003](../spec/10_TTS_RUNTIME.md#m10-tm-003) | M10.S04、M9.V01 | P9-T05 | T-TTS-05、T-TTS-06、T-SWITCH-04 | NOT_RUN |
| [M10-FR-004](../spec/10_TTS_RUNTIME.md#m10-fr-004) | M10.S04、M10.S05、M9.V01 | P9-T05 | T-TTS-06 | NOT_RUN |
| [M10-NUM-001](../spec/10_TTS_RUNTIME.md#m10-num-001) | M10.S05 | P9-T01、P9-T02、P9-T05 | T-TTS-06 | NOT_RUN |
| [M10-NUM-002](../spec/10_TTS_RUNTIME.md#m10-num-002) | M10.S05、M9.V04 | P9-T02、P9-T07 | T-TTS-04、T-SWITCH-07 | NOT_RUN |
| [M10-ERR-001](../spec/10_TTS_RUNTIME.md#m10-err-001) | M10.S02 | P9-T01 | T-TTS-02 | NOT_RUN |
| [M10-ERR-002](../spec/10_TTS_RUNTIME.md#m10-err-002) | M10.S01、M10.S03 | P9-T01、P9-T05 | T-TTS-01、T-TTS-05 | NOT_RUN |
| [M10-ERR-003](../spec/10_TTS_RUNTIME.md#m10-err-003) | M10.S03、M10.S05 | P9-T01、P9-T05 | T-TTS-03、T-TTS-05 | NOT_RUN |
| [M10-ERR-004](../spec/10_TTS_RUNTIME.md#m10-err-004) | M10.S04、M9.V01 | P9-T05 | T-TTS-05、T-SWITCH-08 | NOT_RUN |
| [M10-ERR-005](../spec/10_TTS_RUNTIME.md#m10-err-005) | M10.S04、M10.S05 | P9-T05 | T-TTS-06、T-SWITCH-03 | NOT_RUN |
| [M11-FR-001](../spec/11_AUDIO_PLAYBACK.md#m11-fr-001) | M11.S01、M11.S02、M11.S04、M11.S05 | P9-T03、P9-T04 | T-PLAY-04 | NOT_RUN |
| [M11-FR-002](../spec/11_AUDIO_PLAYBACK.md#m11-fr-002) | M11.S01、M11.S04 | P9-T03、P9-T04 | T-PLAY-03、T-PLAY-04 | NOT_RUN |
| [M11-IF-001](../spec/11_AUDIO_PLAYBACK.md#m11-if-001) | M11.S03 | P9-T04、P9-T05 | T-PLAY-01、T-PLAY-05 | NOT_RUN |
| [M11-IF-002](../spec/11_AUDIO_PLAYBACK.md#m11-if-002) | M11.S02、M11.S03 | P9-T04 | T-PLAY-01、T-PLAY-05 | NOT_RUN |
| [M11-IF-003](../spec/11_AUDIO_PLAYBACK.md#m11-if-003) | M11.S01、M11.S05 | P9-T03、P9-T04 | T-PLAY-02、T-PLAY-04、T-PLAY-05 | NOT_RUN |
| [M11-NUM-001](../spec/11_AUDIO_PLAYBACK.md#m11-num-001) | M11.S02 | P9-T04 | T-PLAY-01、T-PLAY-04 | NOT_RUN |
| [M11-NUM-002](../spec/11_AUDIO_PLAYBACK.md#m11-num-002) | M11.S02 | P9-T04 | T-PLAY-01 | NOT_RUN |
| [M11-NUM-003](../spec/11_AUDIO_PLAYBACK.md#m11-num-003) | M11.S02 | P9-T04 | T-PLAY-01 | NOT_RUN |
| [M11-NUM-004](../spec/11_AUDIO_PLAYBACK.md#m11-num-004) | M11.S01、M11.S02、M11.S05 | P9-T03、P9-T04 | T-PLAY-01、T-PLAY-02、T-PLAY-04 | NOT_RUN |
| [M11-TM-001](../spec/11_AUDIO_PLAYBACK.md#m11-tm-001) | M11.S03、M11.S06 | P9-T04、P9-T05、P9-T07 | T-PLAY-05、T-PLAY-06 | NOT_RUN |
| [M11-IF-004](../spec/11_AUDIO_PLAYBACK.md#m11-if-004) | M11.S03、M11.S05、M11.S06 | P9-T04、P9-T05、P9-T07 | T-PLAY-02、T-PLAY-04、T-PLAY-05 | NOT_RUN |
| [M11-TM-002](../spec/11_AUDIO_PLAYBACK.md#m11-tm-002) | M11.S04、M11.S05 | P9-T04 | T-PLAY-02、T-PLAY-05 | NOT_RUN |
| [M11-TM-003](../spec/11_AUDIO_PLAYBACK.md#m11-tm-003) | M11.S03、M11.S04、M11.S05 | P9-T04、P9-T05、P9-T07 | T-PLAY-05 | NOT_RUN |
| [M11-TM-004](../spec/11_AUDIO_PLAYBACK.md#m11-tm-004) | M11.S01、M11.S03、M11.S06、M9.V01 | P9-T04、P9-T05、P9-T07 | T-PLAY-05、T-SWITCH-04 | NOT_RUN |
| [M11-TM-005](../spec/11_AUDIO_PLAYBACK.md#m11-tm-005) | M11.S03、M11.S05、M10.S04 | P9-T04、P9-T05、P9-T07 | T-PLAY-05 | NOT_RUN |
| [M11-FR-003](../spec/11_AUDIO_PLAYBACK.md#m11-fr-003) | M11.S04 | P9-T04、P9-T07 | T-PLAY-03、T-PLAY-06 | NOT_RUN |
| [M11-IF-005](../spec/11_AUDIO_PLAYBACK.md#m11-if-005) | M11.S04 | P9-T04 | T-PLAY-03、T-PLAY-05 | NOT_RUN |
| [M11-ERR-001](../spec/11_AUDIO_PLAYBACK.md#m11-err-001) | M11.S03、M11.S04、M11.S06 | P9-T04、P9-T07 | T-PLAY-03、T-PLAY-05、T-PLAY-06 | NOT_RUN |
| [M11-ERR-002](../spec/11_AUDIO_PLAYBACK.md#m11-err-002) | M11.S04、M11.S06 | P9-T04、P9-T07 | T-PLAY-03、T-PLAY-05、T-PLAY-06 | NOT_RUN |
| [M11-ERR-003](../spec/11_AUDIO_PLAYBACK.md#m11-err-003) | M11.S03、M11.S05、M11.S06 | P9-T04、P9-T07 | T-PLAY-06 | NOT_RUN |

### V06-01 独立 matrix profile（v1 开发接口冻结）

真实双节点数值与布局已在 HOST 复核；停写、IRQ、DEPLOY、性能和板级门待验证。[合同与开放项](../spec/implementation/M5_M6_M7_MATRIX_JOB_V1.md)
