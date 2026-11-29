# 实际命令

- ARM 模块通过上轮 P7-001 的 raw/build-arm.ps1 构建，依次在 edf5238 和 558b845 使用 -Output build/t5-arm-guard-only、-Output build/t5-arm-guard-log-controlled，均传入 -Vectors build/t5-full-replay-r3。
- 投影客户端在 Ubuntu PetaLinux VM 中执行：

  ~~~sh
  "$HOME/p3-002-work/mic-live-ps01/arm-cxx" -x c -std=gnu11 -mcpu=cortex-a9 \
    -mfpu=neon -mfloat-abi=hard -O2 -Wall -Wextra -Werror -static t5-exec-check.c -o t5-exec-check
  ~~~

- 三套 kit 各自校验 SHA256SUMS 后经 scripts/benchmark/p1_004_board_uart.ps1 传输。板上 root shell 执行的关键命令：

  ~~~sh
  cd /tmp/t5-m5-guard-only-kit
  sh ./run-board-pair.sh /tmp/t5-m5-tx-01 --run-t5-m5-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair
  cd /tmp/t5-m5-exec-kit
  sh ./run-exec-pair.sh /tmp/t5-m5-exec-01 --run-t5-exec-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair
  cd /tmp/t5-m5-log-controlled-kit
  sh ./run-exec-pair-log-controlled.sh /tmp/t5-m5-exec-02 --run-t5-exec-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair ambient
  sh ./run-exec-pair-log-controlled.sh /tmp/t5-m5-exec-03 --run-t5-exec-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair quiet
  sh ./run-exec-pair-capture.sh /tmp/t5-m5-exec-04 --run-t5-exec-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair quiet
  cd /tmp/t5-m5-exec-kit
  sh ./run-exec-pair-capture.sh /tmp/t5-m5-exec-05 --run-t5-exec-pair /tmp/t5-board-run-01 /tmp/t3-board-run-01/t3-navigator-board-pair quiet
  ~~~

- 每轮用 tar -czf 打包板上单轮证据目录，并以板端 sha256sum 和串口传输哈希核对主机回传的压缩包。
