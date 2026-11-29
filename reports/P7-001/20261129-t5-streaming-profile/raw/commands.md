# 执行记录

宿主在隔离的 T5 worktree 运行。ARM32 构建通过现有 Ubuntu PetaLinux VM。原项目的 VM 路径经构建目录 junction 使用，原模型、配置和 SDK 保持对应冻结来源。

~~~powershell
python scripts/model_preparation/generate_hal_projection_tables.py --bundle build/t5-product-final --t5-panel-cache --output build/t5-stream-assets/hal_projection_tables-r2.inc
python scripts/model_preparation/generate_hal_projection_tables.py --navigator-16x16 --bundle D:/Github_Project/ASR_Accelerator/build/tests/navigator-16x16-candidate --output build/t5-stream-assets/t3-repeat.inc
pwsh -NoProfile -File scripts/build/build_p6_002_navigator_runtime.ps1 -RunId t5-profile-panel-r2 -HalTable build/t5-stream-assets/hal_projection_tables-r2.inc
pwsh -NoProfile -File scripts/build/build_p6_002_navigator_runtime.ps1 -RunId t5-profile-t3-matched-r1 -HalTable build/t5-stream-assets/t3-repeat.inc
~~~

T3 内核编译预置 issue9-kmod16-r2 公共控制、板级和投影头文件。在同一固定内核树上运行 [Kbuild](t3-matched-kbuild.sh)。T5 模块来自 [已上板验证的 558b845 构建](../../../P7-002/20261129-t5-m5-tx-init/raw/final-build-identity.json)。

通过 UART 发送 [P6-001 原 PCM 压缩包](D:/Github_Project/ASR_Accelerator/reports/P6-001/20261125-navigator-cpu-backlog/raw/microphone.pcm32le.gz) 到 /tmp/t5-stream-pcm.gz。T3 的初轮 ARM32 程序、mic-live-stream、旧模块和模型 delta 用单个压缩包预置到 /tmp/t5-stream-profile-kit 并校验各文件。板上从 SD 原始模型执行 apply-model-delta 后写 /tmp/t5-stream-assets/model.offline.onnx，再从上述 PCM 归档解压 microphone.pcm32le，两者哈希见 [实测预置输出](prestage-board.log)。

~~~powershell
pwsh -NoProfile -File reports/P7-001/20261129-t5-streaming-profile/raw/board-campaign.ps1 -ArmRun t5-profile-panel-r2
pwsh -NoProfile -File reports/P7-001/20261129-t5-streaming-profile/raw/board-campaign.ps1 -ArmRun t5-profile-panel-r2 -MatchedT3ArmRun t5-profile-t3-matched-r1 -Number 2
python -X utf8 tests/dma/board/check_t5_streaming_pair.py reports/P7-001/20261129-t5-streaming-profile/raw/t5-stream-profile-02 --result-json reports/P7-001/20261129-t5-streaming-profile/raw/paired-profile-02.json
python -m unittest discover -s tests/dma/board -p 'test_*.py'
~~~

旧版回归的 8×8 冻结生成物位于原项目 model/prepared/20261123-navigator-8x8-reference。首次发现隔离 worktree 缺该目录，接入原目录后 48 项通过。两个串口证据包从板端完整回传并验证 SHA-256，解包到本 raw 目录得到 checker 需要的证据树。
