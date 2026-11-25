# 领航者 XC7Z020 PetaLinux 启动平台

2026-11-21，Windows 和 Vivado 2025.2。通过 `validate_bd_design` 与 `write_hw_platform -fixed` 导出 PS 启动平台，Vivado 退出码 0。XSA ZIP 完整性通过，含硬件描述和 `ps7_init.c/.h/.tcl`。XSA SHA-256 为 `9c5dd3f1f3a049b1b97cd67597a025e48012a16852b9239c8e29213ae3717272`。[构建入口](../../../scripts/build/build_navigator_ps_xsa.tcl) · [XSA](../../../build/board/navigator_ps_xsa_fixed_20261121/navigator_ps.xsa) · [Vivado 日志](raw/vivado-export.log) · [导出参数](raw/ps_settings.txt)

| 配置 | 取值与来源 |
|---|---|
| 器件 | `xc7z020clg400-2`，项目固定板卡 |
| PS 时钟与 DDR | 33.333 MHz；两颗 x16、每颗 4 Gbit DDR3L，合计 1 GiB；配置采用随板 Vitis 指南第 33 页的兼容 `MT41K256M16 RE-125`；Vivado 选用 533.333 MHz DDR 时钟 |
| MIO | BANK500 3.3 V、BANK501 1.8 V，源自《ZYNQ7010_7020核心板原理图_2V5》第 4 页 |
| 串口 | UART0、MIO14/15、115200，源自 Vitis 指南第 31–32 页和 PS IO 表 |
| microSD | SD0、MIO40–45，源自载板原理图与 PS IO 表。载板 V3.9 第 2、5 页标明 `SD_CD` 接 `PS_MIO10`，该信号已在第二版 XSA 中启用。写保护保持禁用。 |
| 最小启动 | TTC0 已启用，XSA 只含 PS，首版从 SD 卡启动并通过 USB‑UART 验收 |

Ubuntu 22.04 官方 OVA 和 Oracle VirtualBox 7.2.22 安装包均已从官方源获取并验证 SHA-256，Windows 也验证了 Oracle 的 Authenticode 签名。VirtualBox 的管理员启动被 Windows 取消，Linux 虚拟机和 PetaLinux 镜像构建待继续。AMD 官方安装包 `petalinux-v2025.2-11160223-installer.run` 的 MD5 为 `9471dceff1cb5e90654c74a965852ded`，本机访问下载入口时超时。[Oracle 发布目录](https://download.virtualbox.org/virtualbox/7.2.22/) · [Ubuntu 官方镜像](https://cloud-images.ubuntu.com/releases/jammy/release/) · [AMD 下载入口](https://www.amd.com/en/support/downloads/adaptive-socs-and-fpgas/embedded-software.html)

E: SD 卡仍为既有 MBR/FAT32。首启镜像计划使用 RAM 根文件系统并复用 FAT32，使首轮测试可保留 SD 卡现有分区和文件。Linux 构建、SD 卡写入/读回与实板启动均为待执行。[文件备份](../../../build/board/sd_e_backup_20261121_214055) · [P1-003 执行范围](../../../docs/verification/P1_003_RUNTIME_SMOKE.md)

用户随后提供了 AMD 安装包。实测 MD5 与 AMD 公布的值一致，SHA-256 为 `0dbc730a44d1c61d117b5fc5b84a0c20d4d919a3b1be9438f5b0f21022a64042`。Ubuntu 虚拟机数据目录设在 D 盘项目的 `build/board/navigator_linux_vm/`。首启构建脚本选用 `petalinux-image-minimal` INITRD，并在生成后检查 FIT 包中的 RAM 根文件系统。脚本通过 Bash 语法检查，实际 PetaLinux 构建待虚拟机启动。[镜像构建入口](../../../scripts/build/build_navigator_petalinux.sh)

复核载板原理图后修正了首版遗漏的卡检测配置。第二版 XSA 通过 Vivado 导出和 ZIP 完整性检查，`ps7_init.c` 中的 `SDIO0_CD_SEL` 为 10，虚拟机收到的 XSA 与 Windows 源文件 SHA-256 一致。首版 XSA 和日志保留作历史记录。[修正后的 XSA](../../../build/board/navigator_ps_xsa_sd_cd_20261121/navigator_ps.xsa) · [校验值](raw/navigator_ps_sd_cd.sha256) · [Vivado 日志](raw/vivado-export-sd-cd.log) · [导出参数](raw/ps_settings_sd_cd.txt) · [Linux 构建记录](../20261121-navigator-petalinux/summary.md)
