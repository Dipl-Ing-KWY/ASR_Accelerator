# 领航者 Vitis 工作区与串口

Windows 上使用 Vitis Unified IDE 2025.2 及修正后的领航者 XSA。平台 `navigator_linux` 使用 `ps7_cortexa9_0` 的 Linux domain，`uart_hello` 构建退出码为 0。示例为 ARM EABI5 hard-float ELF32，解释器为 `/lib/ld-linux-armhf.so.3`。[Vitis 构建日志](vitis-create.log) · [ELF 检查](uart-hello-readelf.txt) · [打开工作区](../../../scripts/build/open_navigator_vitis.cmd)

Vitis Serial Monitor 实测以 COM3、115200 连接。发送回车后，板卡返回 `navigator-linux login:`。安装的 Eclipse CDT Serial Monitor 1.0.2 会显示每次本地键入，同时发送给板端并显示板端返回的字符。Linux 控制台回显开启时，输入显示两次，退格后可能残留一份显示。该版本的扩展配置不含本地回显开关。[扩展上游记录](https://github.com/eclipse-cdt-cloud/vscode-serial-monitor/issues/157)

备用串口入口使用便携 PuTTY 0.85，参数为 COM3、115200、8N1、无流控。官方发布清单的 SHA-256 与下载文件一致，Windows Authenticode 验证有效。该版本的串口默认关闭本地回显和本地行编辑，退格发送 DEL。PuTTY 实板复测等待 COM3 释放。[串口启动入口](../../../scripts/build/open_navigator_uart.cmd) · [PuTTY 官方版本](https://www.chiark.greenend.org.uk/~sgtatham/putty/latest.html)
