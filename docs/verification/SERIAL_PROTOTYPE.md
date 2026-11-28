# 串口上位机阶段 A 操作与验收

阶段 A 复用已连接的领航者控制台和现有有限 ASR 程序。PC 只识别 M4 的 JSONL，定稿到达时请核对控制台是否有混流，再人工选择保存或总结。[串口规格](../spec/09A_PS_SERIAL_PROTOTYPE.md) · [现有实麦入口](NAVIGATOR_MIC_LIVE.md)

## 本机回放

在仓库根目录运行。回放使用真实 CPU_ONLY 基准文本和合成的控制台帧，不访问串口。

```sh
python3 scripts/host/serial_app.py \
  --input tests/ps_only/serial_app/fixtures/console_demo.synthetic.jsonl \
  --save build/serial-final.txt
```

交互终端看到完整 `Final` 后可以输入 `:summary` 运行本地总结 stub。保存要求新文件路径。定稿转录按原 UTF-8 文本保存；stub 仅用于验证人工调用与结果展示。

## 连接领航者

1. 核对实际 PC 端口、波特率及 USB 串口桥与板卡连接。建议先录下启动状态，择板空闲时打开串口并检查 RTS/DTR 打开动作是否影响复位。退出占用同一个端口的其他程序。
2. 安装依赖并打开上位机。以下 `COM3` 是历史板测端口，按当前主机替换。默认 115200 8N1，无硬件或软件流控。

   ```sh
   python3 -m pip install -r scripts/host/requirements-serial.txt
   python3 scripts/host/serial_app.py --port COM3
   ```

3. 使用已验证的镜像、模块、模型和音频入口完成准备。输入 `:arm` 建立本次 PC run，再用 `:send <人工选定的原板端命令>` 启动有限录音。沿用现有板测入口的参数，把桥接器和识别器的 stderr 分别记到独立的板端文件。确认把 JSONL stdout 保留在本控制台。每次试验使用新的日志与录音路径。[采集命令](../../tests/dma/board/run_p6_001_mic_live.sh)
4. 观察 `Partial` 展示和唯一 `Final`。跟同一输入的已锁定参考比较完整文本，然后用 `:save <新路径>` 保存，用 `:summary` 运行独立 PC stub。遇到混流、截断或错过定稿，标记该轮未知并按验证过的流程重新采集。
5. 输入 `:quit` 退出 PC 接收器。只有 `:send` 会写串口，退出或断开不构成板端停止命令。实麦完成后按原板测步骤核对 DMA 停写和资源回收。

阶段 A 记录 PC 端口、波特率、板/模型/软件身份、读到的文本和参考对照、诊断日志及总结结果。控制台看到 final 表示收到文本，资源回收需要独立板端证据。阶段 B 的自动控制须另取 UART 独占证据。

领航者已通过一次真实麦克风 → COM3 → PC 保存及人工总结 stub 验证。板端 tee、串口收到的 JSONL 和同录音 CPU_ONLY 回放逐条核对。复跑可使用 [实麦运行脚本](../../tests/end_to_end/serial_app/run_navigator_console_capture.sh)、[PC 实机取证入口](../../tests/end_to_end/serial_app/capture_navigator_console.py)和[独立检查器](../../tests/end_to_end/serial_app/check_navigator_console.py)。板端资产、执行命令和已验证范围见[本轮板测](../../reports/P8-S04/20261127-navigator-console-live/summary.md)。

## 阶段 B 主机 mock

安装 nlohmann/json 3.11.3 的 C++ 头文件，再构建 PS 侧验证程序。头文件在非标准目录时可以设置 `SERIAL_JSON_INCLUDE`。测试自行创建 Linux PTY，连接另一端的独立上位机判据。

```sh
bash scripts/build/build_serial_prototype.sh build/tests/serial-mock
SERIAL_MOCK_BIN=build/tests/serial-mock/serial_app \
  python3 -m unittest discover -v -s tests/end_to_end/serial_app -p test_mock_pty.py
```

`serial_app --mock-pty /dev/pts/N` 仅接受 Linux PTY，配套 [主机 mock 配置](../../configs/application/serial_mock_v1.json) 使用固定 1 秒有限源。`start` 后等待 `RUNNING`，`stop` 置 pending 后仍送完本轮，按 `final`、`state READY/COMPLETED` 的顺序发送。`source-fault`、`cleanup-fault`、`oversize` 由命令行 `--scenario` 选择。状态和事件字段见 [serial_v1 schema](../spec/schemas/serial_v1.schema.json)。

`status` 回复保留最近完成一轮的 outcome。`state` 事件的 outcome 归该事件的 session，`RUNNING` 和 `DRAINING` 的 outcome 为 null。

真实 UART 的应用模式以目标设备的独占与回退试验为准。当前物理串口继续使用阶段 A，实机交接见 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12)。

同一提交的 mock 已通过目标 PetaLinux ARM32 链接及板上 `/dev/pts` 单会话检查。目标启动需要随当前 SD 包提供的 `libstdc++.so.6` 与 `libgcc_s.so.1`，测试在进程范围显式设置 `LD_LIBRARY_PATH`；实际 `ttyPS0` 仍是 kernel console 和登录 shell。 [ARM32 取证与当前阻塞](../../reports/P8-S04/20261127-navigator-console-live/summary.md)

## 阶段 B 同次启动实麦试验

领航者 V2 使用第二根 USB 数据线把 USB Slave 暴露为 Windows COM4 / Linux `ttyGS0`，保留原 USB_UART COM3 / `ttyPS0`。A9 上的真实有限源由 `serial_app` 调用固定 helper。`--mic-finite CONFIG /dev/pts/N` 用于 PTY 注入验证。`--mic-uart-lab CONFIG` 只允许 `ttyPS0`，运行时检查 kernel console 已注销且 USB 维护链路处于 configured。上板使用前须由独立维护端实际验证释放和恢复，按 [同次启动报告](../../reports/P8-S04/20261127-maintenance/summary.md) 的命令留证。

该试验保持原 SD 启动镜像，验证 UART 实体传输、有限实麦、物理拆线和同启动回退。专用启动配置及跨重启隔离留在 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12)。[USB3320 初始化与恢复问题](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13)

## PC 串口工作台

在有图形桌面的 Linux 主机安装 Python Tkinter、pySerial 和中文字体（例如 Noto Sans CJK SC）。同一个窗口顶部可切换「Linux 串口调试」与「ASR 控制（PTY）」。切换会关闭旧连接并丢弃尚未发送的命令。待连接关闭后，点击「连接」打开所选模式的端口。

```sh
python3 -m pip install -r scripts/host/requirements-serial.txt
python3 scripts/host/serial_app.py --control-ui
```

### Linux 串口调试（阶段 A）

选择「Linux 串口调试」，输入当前 Linux 主机上的串口路径（例如 `/dev/ttyUSB0` 或 `/dev/serial/by-id/…`）和波特率，默认 115200 8N1，无流控。点击「连接」后，串口输出区域会持续显示板端日志，包括尚未换行的 shell 提示符。串口输出区保留最近 20 万字符。

在「手动命令」输入一行，点击「发送」或按回车，将该行以 CR 结尾发送。要接收本轮 ASR 转录，先点击「准备接收转录」，再手动发送现有有限录音命令。收到完整定稿并核对后可保存，或点击「核对后总结」运行本地总结 stub。连接、切换模式和断开均不会发送终端命令。

「ASR 模型与量化」预留模型、量化方式和「应用切换」控件。当前控件禁用，板端仍使用原型的固定模型和运行配置。后续由板端提供受支持的模型与量化组合，界面在收到板端切换结果后更新当前配置。

### ASR 控制（阶段 B PTY 原型）

选择「ASR 控制（PTY）」，使用现有的 PTY 或通过启动参数提供本地 mock。指定 mock 后可留空 PTY 路径，点击「连接」启动本地有限源。

```sh
python3 scripts/host/serial_app.py --control-ui \
  --mock-binary build/tests/serial-mock/serial_app
```

收到实例后，点击「确认实例并查询」。仅在状态同步且设备 READY 时启用「开始」。运行中可用「结束本轮」请求自然收尾，窗口显示待停和处理进度。断开、异常帧或命令超时后，界面禁用控制并要求按提示重新确认；先前未确认的定稿无法通过状态查询补回。

实时转录显示当前会话的最新快照。收到完整非空定稿和成功终态后，上位机以板端实例和会话 ID 保存到 PC 本地数据库。新录音和重开窗口后仍可从列表选择旧会话，再用「保存定稿」导出 UTF-8 文本。Windows 数据库位于 `%LOCALAPPDATA%\ASRAccelerator\serial-transcripts.sqlite3`。当前工作台仅调试录音和转录。ASR 控制模式使用固定 115200 的 Linux PTY，实机控制以 P8-S04 为准。

在配置好的图形桌面或 Xvfb 上复跑窗口联调：

```sh
SERIAL_MOCK_BIN=build/tests/serial-mock/serial_app \
  python3 -m unittest discover -v -s tests/end_to_end/serial_app
```

### ASR 控制（实体串口）

Windows Tk 工作台可以连接已经移交给板端应用的 COM3。实验中 COM4 保持独立维护和回退通道。需要先按[串口移交步骤](../../reports/P8-S04/20261127-maintenance/summary.md)确认板端控制台已释放并启动应用，再关闭可能占用 COM3 的串口终端。

```powershell
python scripts/host/serial_app.py --control-ui --ui-mode physical --ui-port COM3
```

点击「连接」后等界面显示应用实例，再点击「确认实例并查询」。板端可录音时选择「音源」并点击「开始」，界面立即显示请求进度，再显示准备中和录音转录中。`RUNNING` 由板端首条处理进度确认。点击「刷新板端状态」单独查询板端，并显示响应状态和时间。录音期间「结束本轮」请求有限窗口自然收尾。断开或重新打开后须重新确认实例，可直接查看 PC 已收到并完成的历史。工作台的「Linux 串口调试」模式仍用于人工终端。

当前板端配置支持板载麦克风，采集固定 305,835 个样本，采样率 16 kHz，约 19.1 秒。变更时长、持续转录及外部音频输入见 [Issue #16](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/16)。识别器每次开始时的初始化延迟见 [Issue #15](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/15)。

Windows 实机脚本在同一 Tk 界面上调用控制按钮，并保留串口帧、界面状态与板端证据。参见 [PC 实机验收](../../reports/P8-S04/20261127-pc-gui-live/summary.md)及[独立测试入口](../../tests/end_to_end/serial_app/test_navigator_gui_board.py)。

### 日常启动

将已校验的板端二进制、音频固件、驱动与启动脚本作为普通文件保存在 SD 卡 `asr-lab-v1/`。板端仍从原 SD 镜像启动，应用加载到本次启动的 RAM。打包用 `python scripts/build/package_navigator_serial_lab.py <new-output-directory> --arm-build <ARM32构建目录>`，产出同名目录和 `.tgz`。构建目录须包含 `serial_app`、`asr-sherpa-hybrid` 和 `mic-live-stream`。安装时将该目录复制到启动分区，放在 `BOOT.BIN` 同级。

已运行板端应用时只打开 PC 工作台。连接、关闭及重连由 PC 界面处理，板端继续保持应用模式。Windows PowerShell 从仓库根目录运行：

```powershell
& scripts/host/start_navigator_serial_lab.ps1 -Action Open
```

冷启动前先拔下 USB Slave 线，保留 USB_UART。上电后从原 COM3 启动控制台执行下面的冷启动入口。按提示插入 USB Slave 线，确认 Windows 已枚举维护口并输入 `ATTACHED`。也可以分开执行 `-Action Prepare` 和 `-Action Start`。默认业务端口为 COM3，默认维护端口为 COM4，可通过 `-AppPort` 和 `-MaintenancePort` 修改。应用直接从 SD 的校验包加载。带线冷启动的问题见 [Issue #13](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13)。

```powershell
& scripts/host/start_navigator_serial_lab.ps1 -Action Bootstrap -ColdStart
```

启动阶段输出 `P8_WARM_LOADING`，识别器预热成功后输出 `P8_WARM_READY`，随后移交 COM3。预热时麦克风设备保持关闭。退回人工登录终端时，先在 PC 断开业务端口，等正在录的有限会话正常结束，再从维护口运行 `-Action Restore -HostTxStopped`。跨重启的业务串口隔离与维护口自启动继续由 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) 跟踪。

### 查看性能 Profile

点击工作台顶部「性能 Profile」。ASR 控制模式的当前连接页统计 PC 到回复的往返，以及从开始命令到首条非空预览、定稿和成功终态的间隔。PC 单调时钟包含串口传输与界面调度。两种模式都可导入文件，按组查看并点击表头排序，也可按名称筛选阶段、算子或节点。

「导入 Profile」接受已有的 P1-004 基准 JSONL、ORT kernel trace JSON，以及包含 `ASR_PROFILE`、`MIC_PROFILE`、`ASR_HYBRID_OP_PROFILE`、`ASR_HYBRID_HAL_PROFILE` 或 `ASR_HYBRID PROFILE` 的诊断日志。可以直接用仓库的 [领航者 ORT 样例](../../reports/P1-004/20261122-navigator-b1/profile/ort-intra1_2018-03-09_13-29-26.json) 查看热点。现有板端程序可用 `ASR_PROFILE_STREAM=1` 或 `ASR_PROFILE_PROJECTION=1` 收集适用测点，沿用原入口将诊断写入独立日志，然后导入 PC。板端测点的启用、取证和实测口径见 [性能基准](PERFORMANCE_BENCHMARK.md)。

表格显示次数、累计、平均、P95、最大值和可用的 CPU 累计时间。P95 使用最近秩法。基准 RTF 来自 utterance 行的服务时间和音频时长。M4、Custom Op、HAL、M5 和 ORT 的累计时间可能重叠，比较同一组，或使用该组的 `total`/`wall` 行。导入在后台执行，文件最大 64 MiB。串口协议继续传状态与文本，板端细分耗时通过诊断文件查看。

<a id="领航者手工-tts-播报"></a>

## 领航者语音工作台

同一个 `voice_serial_v2` 工作台提供三种工作模式。部署沿用冻结的 CPU_ONLY ASR、Huayan x_low 双线程 TTS 和 E 标签 RX/TX 镜像。

| 工作模式 | 使用方法 |
| --- | --- |
| 仅 ASR | 选中后自动监听。对板载麦克风说话，结果出现在「语音转录」。 |
| 仅 TTS | 在「手动播报」输入中文并点击「播报」。 |
| 半双工复读 | 说一句并停顿。最后检出语音约 3 秒后，板端结束收音并把本轮非空转录读出来，实际排空并静音后继续监听。 |

输入波形来自板载麦克风，纵轴自动缩放并显示 PCM 刻度。输出波形来自送往扬声器的 PCM，采用固定刻度。麦克风灵敏度调节语音触发阈值，扬声器数字电平调节下一条播报的振幅。拖动滑块后点「应用音频参数」。波形与工作模式需板端 hello 宣布相应能力。断句后还需 ASR 收尾和 TTS 合成。

双击 [navigator_tts_debug.cmd](../../scripts/host/navigator_tts_debug.cmd)，或从仓库根目录运行以下命令。脚本依次准备维护口、启动或复用板端服务、打开工作台并自动连接 COM3。

```powershell
& scripts/host/start_navigator_serial_lab.ps1 -Action Launch -VoiceTts
```

SD 根目录需有 [TTS 板端基础包](../../artifacts/board/20261128-p9-t06-tts-serial-r2/navigator-tts-serial.tar)，旧版验证包可由启动脚本校验后自动升级。启动脚本首次经 COM4 上传并核验 [语音工作台增量包](../../artifacts/board/20261128-navigator-voice-workbench/voice-workbench.tgz)，后续从 SD 复用。原有 `asr-lab-v1` 和 `p1-003-smoke` 负责串口移交与运行库。冷启动时先让 COM3 进入已登录的 Linux shell。USB Slave 提供独立维护口（本配置为 COM4）。若脚本提示等待 COM4，接入 USB Slave 数据线，脚本检测到端口后会继续。本次开机保留 USB Slave 连接即可反复使用工作台。

USB3320 初始化超时会让维护口无法枚举。如果启动提示当前开机的探测失败，拔掉 USB Slave 数据线，彻底断电再上电。等 Linux shell 就绪后重新启动，看到等待 COM4 的提示再接线。[USB3320 初始化与恢复问题](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13)

文本最多 200 个 Unicode 字符。活动播报占用一个请求槽，断线或超时后显示结果未知并避免重复提交。退回维护模式时先断开工作台，再经 COM4 执行恢复。

```powershell
& scripts/host/start_navigator_serial_lab.ps1 -Action Restore -VoiceTts -HostTxStopped
```

后续思考模型的接入点是 GUI 所有者线程的 `ControlWindow.submit_tts(text)`。手工按钮调用同一方法，返回板端命令关联 ID。独立上位机适配器可用 `VoiceSession.submit_tts(text) -> bytes` 生成经过校验的 v2 `speak` 帧，由其串口发送器提交一次。受理回复确认板端已接收，完成以对应的 `tts_end` 为准。[协议与限值](../spec/09B_SPEECH_MODE_CONTROL.md#7-串口-voice_serial_v2-扩展)
