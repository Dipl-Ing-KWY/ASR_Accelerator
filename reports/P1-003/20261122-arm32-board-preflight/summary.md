# 领航者 ARM32 板上预检

2026-11-22 用户从开发板 Linux 串口提供以下输出。实板启动与登录已确认。此记录关联 P1-003、M4.S02、M4.S05 和 T-RUNTIME-01。

| 检查 | 板端结果 |
|---|---|
| `uname -m` | `armv7l` |
| `grep -c '^processor' /proc/cpuinfo` | 2 |
| `free -m` 输出原值 | 总量 1028268，已用 16124，可用 963824，Swap 0 |
| `ls -l /lib/ld-linux-armhf.so.3` | 文件存在，具有执行权限，122312 字节 |

测试包复用交叉构建的 ARM32 probe、patched sherpa-onnx、ORT 1.24.4 和 PC 验收的原图、探针图及同一份 WAV。根据 `DT_NEEDED` 加入同一 Cortex‑A9 工具链的 `libstdc++.so.6` 与 `libgcc_s.so.1`。用 `readelf` 对照当前 SD 镜像的 RAM 根文件系统，核验 ELF32 ARM hard-float、解释器、共享库依赖和导入的版本节点。12 个测试文件的 SHA-256 均已复核。[ABI 检查](abi-check.txt) · [测试包](../../../artifacts/deploy/20261122-p1-003/p1-003-smoke) · [校验清单](../../../artifacts/deploy/20261122-p1-003/p1-003-smoke/SHA256SUMS)

`run.sh` 把文件复制到独立的 `/tmp` 目录，核验清单后运行原图和探针图，留下两个进程的 stdout 和 stderr。脚本检查原图与探针图均报告 PC 基线文本及 9 次 decode，并核对探针轨迹严格为 1 至 9。用主机模拟 runner 检查了匹配退出 0、少一次探针调用退出 1。[匹配用例](runner-matching.txt) · [缺少调用用例](runner-missing-trigger.txt)

将 `p1-003-smoke` 目录放在 SD 卡 FAT 分区根目录。板端如需手动挂载，先确认实际分区节点，领航者首个 SD 控制器通常为 `/dev/mmcblk0p1`。然后以实际挂载路径运行 `sh /mnt/sd/p1-003-smoke/run.sh`。若串口软件将一次多行粘贴连成同一行，逐条运行命令。

测试包已复制到 `E:\p1-003-smoke`。12 个测试文件和 `SHA256SUMS` 的读回值全部匹配。写入前 Windows 将该卷标记为 dirty，只读 `chkdsk` 扫描返回 0 且未发现文件系统错误。三个启动文件校验通过。[SD 读回记录](sd-test-bundle-readback.txt)

实板将卡自动挂载到 `/run/media/mmcblk0p1`。因普通账号缺少读取权限，借助 `sudo cp` 将包复制到普通账号拥有的临时目录并调整所有者，随后运行 `sh "$work/run.sh"`。ARM32 原图和探针图均已通过。[板上烟测结果](../20261122-arm32-board-smoke/summary.md)
