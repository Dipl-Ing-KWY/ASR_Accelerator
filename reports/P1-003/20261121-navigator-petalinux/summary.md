# 领航者 PetaLinux 首启构建

2026-11-24 已在同一张 SD 卡验证 ttyPS0 自动登录。配置、验证记录和镜像恢复方式见[串口自动登录](../20261124-navigator-serial-autologin/summary.md)。

Windows 上的 VirtualBox 7.2.22 位于 `D:/VirtualBox/`。Ubuntu 22.04.5 LTS 虚拟机 `Navigator-PetaLinux-2025.2` 与 VDI 存在项目 D 盘的 `build/board/navigator_linux_vm/`。首次启动验证了 x86_64、8 个 vCPU、8 GiB 配置内存及扩容后的根分区。虚拟机已通过仅绑定 Windows 本机回环地址的 SSH 接入。[虚拟机配置](raw/virtualbox-vm.txt) · [Linux 环境](raw/guest-status.txt)

AMD PetaLinux ARM 工具链 2025.2，安装包 MD5 `9471dceff1cb5e90654c74a965852ded` 在 Windows 和虚拟机内均已校验。修正 Ubuntu locale 命令的行尾后，安装器通过宿主工具和库检查，ARM 组件及 XSCT 安装完成。无需启动 TFTP 服务即可生成 SD 启动镜像。[依赖修复](raw/guest-prerequisites-repair.log) · [安装日志](raw/petalinux-install.log)

首启工程使用 Vivado 2025.2 导出的领航者 PS XSA。AMD 配置工具自动识别 UART0 115200 与主 SD0。根文件系统选 `INITRD` 和 `petalinux-image-minimal`，沿用 SD 卡的 FAT32 分区。构建脚本明确把安装目录传给 AMD `settings.sh`，首次调用缺失该参数的退出记录仍保留。[PS XSA](../20261121-navigator-ps-xsa/summary.md) · [有效配置](raw/petalinux-effective-config.txt) · [构建脚本](../../../scripts/build/build_navigator_petalinux.sh)

载板复核确认 microSD 卡检测接 MIO10。Vivado 重新导出带该引脚配置的 XSA，Ubuntu 和 Windows 两端 SHA-256 一致。最终首启镜像使用第二版 XSA。构建入口支持复用现有工程并将新输出放入独立目录。[修正后的 PS 配置](../20261121-navigator-ps-xsa/summary.md) · [虚拟机内的 XSA 校验值](raw/guest-navigator-ps-sd-cd.sha256)

首轮 BitBake 报告 5953 个正式构建任务全部完成，其中 4983 个由缓存满足。97 条 `ERROR` 均来自 sstate 恢复任务，工具最终返回 255。已保留首轮日志，并在同一工程导入修正后的 XSA 执行增量构建。[首轮日志](raw/petalinux-build-r2.log) · [首轮退出码](raw/petalinux-build-r2.exit) · [修正版构建日志](raw/petalinux-build-sd-cd.log)

2026-11-22，修正版通过 PetaLinux 构建与打包，退出码 0。Bootgen 读出 `BOOT.BIN` 中的 Zynq FSBL 与 U-Boot。U-Boot 启动脚本从 FAT 分区读取 `image.ub`。FIT 的默认配置选用 ARM Linux 6.12.40、设备树和 RAM 根文件系统，内含设备树确认 SD0 卡检测已启用、DDR 为 1 GiB，启动参数为 `console=ttyPS0,115200 earlycon root=/dev/ram0 rw`。[修正版退出码](raw/petalinux-build-sd-cd.exit) · [FIT 清单](raw/image-fit.txt) · [启动包检查](raw/boot-bundle-inspection.txt)

E: 上三个启动文件写入并读回，SHA-256 全部匹配构建清单。E: 保持 MBR 和首分区 FAT32。检查时原目录没有同名启动文件。[交付包](../../../artifacts/board/navigator_petalinux_20261122) · [SHA-256 清单](../../../artifacts/board/navigator_petalinux_20261122/SHA256SUMS) · [SD 读回结果](raw/sd-readback.txt)

实板首启待执行。断电插卡，将载板 `BOOT_CFG` 两位都设为 OFF。连接 `USB_UART`，用 115200、8N1、无流控记录从 U-Boot 到 Linux 登录提示的日志。若 USB 串口已枚举但没有输出，检查 P5 跳帽的 CH34C_RX 与 PS_TX、CH34C_TX 与 PS_RX 连线。SD 拨码来源为领航者载板原理图 V3.9 第 2 页，跳帽连接来源为随板 Vitis 指南第 52 页。[AMD Zynq SD 启动要求](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/File-Partitions)
