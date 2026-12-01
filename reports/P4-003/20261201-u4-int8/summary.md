# U4 双复用离线判据

用原始 ONNX 的 S8 权重和 U0a 捕获的 A/Za 建立 N→M→K 独立 INT64 算术 oracle。先固定两个 A panel，逐个加载 B panel，按 N tile 主序对两个 M tile 计算，精确匹配原 T5 48 个 tile 及两张完整行优先矩阵。主机账本得到 TX 裸数据 688,128 B，若保持 48 个旧 PARAM 则为 688,512 B，RX 49,152 B。OUT 原始单 B panel 工作集 116,736 B，双 B panel 155,648 B；FFN3 分别 30,720/40,960 B。RAM 实配、bank 读写和新包头需以 U3 稳定合同及硬件候选实测。

HOST_REFERENCE PASS。RTL、SYNTH、ROUTE、BOARD、PERF 未运行，deployable=false。

复跑命令使用 U0a 原始模型、原 16×16 bundle 和 build/u0a-int8-oracle，顺序见 raw/ab_reuse_oracle.py。

## 片上 bank 分配候选

以 OUT 的 K=2432 配置物理深度。两个 A panel 共 16 个 64 位 row bank，每行有 608 个 64 位 word，M panel 作为深度选择。每次读出 16 行的 64 位 word，按 K 的低 3 位选出 16 个激活字节。B panel 使用两个 64 位 half-vector bank，每个深度 2432，一拍并行读两个 half；从现有 64 位输入相邻 beat 分别写入。单 B panel 的深度方案粗算 32 + 10 个 512×72 RAMB36 级块，双 B panel 时替换为 20 个 B 块，计算不含其余系统 RAM。本计数假定每个 bank 独立同步读写，工具实际拼深、地址分段、读时钟和外部仲裁仍需测量。继承原 K64 T5 cache 结果时须校准 BRAM 统计边界。

建议单 B panel 先把相同 N tile 的两个 M tile 输出完整后再替换 B，两个 A 常驻，保证 B 写覆盖不会与旧响应竞争。M/N reorder 由冻结输出账本驱动。以上属于 host 端选型，与 U3 新 group 的包容量、边界/恢复及 M5 组提交证据联动后再转入 RTL。
