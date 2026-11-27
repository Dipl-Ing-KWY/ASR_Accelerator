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

实时转录只显示最新快照，定稿标注实例和会话。收到当前会话的完整非空定稿及成功终态后，后台运行本地总结 stub，失败可重试。使用「保存定稿」选择新的 UTF-8 文件。ASR 控制模式使用固定 115200 的 Linux PTY，实机控制以 P8-S04 为准。

在配置好的图形桌面或 Xvfb 上复跑窗口联调：

```sh
SERIAL_MOCK_BIN=build/tests/serial-mock/serial_app \
  python3 -m unittest discover -v -s tests/end_to_end/serial_app
```

### 查看性能 Profile

点击工作台顶部「性能 Profile」。ASR 控制模式的当前连接页统计 PC 到回复的往返，以及从开始命令到首条非空预览、定稿和成功终态的间隔。PC 单调时钟包含串口传输与界面调度。两种模式都可导入文件，按组查看并点击表头排序，也可按名称筛选阶段、算子或节点。

「导入 Profile」接受已有的 P1-004 基准 JSONL、ORT kernel trace JSON，以及包含 `ASR_PROFILE`、`MIC_PROFILE`、`ASR_HYBRID_OP_PROFILE`、`ASR_HYBRID_HAL_PROFILE` 或 `ASR_HYBRID PROFILE` 的诊断日志。可以直接用仓库的 [领航者 ORT 样例](../../reports/P1-004/20261122-navigator-b1/profile/ort-intra1_2018-03-09_13-29-26.json) 查看热点。现有板端程序可用 `ASR_PROFILE_STREAM=1` 或 `ASR_PROFILE_PROJECTION=1` 收集适用测点，沿用原入口将诊断写入独立日志，然后导入 PC。板端测点的启用、取证和实测口径见 [性能基准](PERFORMANCE_BENCHMARK.md)。

表格显示次数、累计、平均、P95、最大值和可用的 CPU 累计时间。P95 使用最近秩法。基准 RTF 来自 utterance 行的服务时间和音频时长。M4、Custom Op、HAL、M5 和 ORT 的累计时间可能重叠，比较同一组，或使用该组的 `total`/`wall` 行。导入在后台执行，文件最大 64 MiB。串口协议继续传状态与文本，板端细分耗时通过诊断文件查看。
