# U4 双复用离线判据

用原始 ONNX 的 S8 权重和 U0a 捕获的 A/Za 建立 N→M→K 独立 INT64 算术 oracle。先固定两个 A panel，逐个加载 B panel，按 N tile 主序对两个 M tile 计算，精确匹配原 T5 48 个 tile 及两张完整行优先矩阵。主机账本得到 TX 裸数据 688,128 B，若保持 48 个旧 PARAM 则为 688,512 B，RX 49,152 B。OUT 原始单 B panel 工作集 116,736 B，双 B panel 155,648 B；FFN3 分别 30,720/40,960 B。RAM 实配、bank 读写和新包头需以 U3 稳定合同及硬件候选实测。

HOST_REFERENCE PASS。RTL、SYNTH、ROUTE、BOARD、PERF 未运行，deployable=false。

复跑命令使用 U0a 原始模型、原 16×16 bundle 和 build/u0a-int8-oracle，顺序见 raw/ab_reuse_oracle.py。
