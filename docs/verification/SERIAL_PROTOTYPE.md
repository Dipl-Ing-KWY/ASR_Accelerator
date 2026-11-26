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
