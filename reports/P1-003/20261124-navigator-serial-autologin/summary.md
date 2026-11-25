# 领航者 PetaLinux 串口自动登录

2026-11-24 · XC7Z020 · COM3 / ttyPS0 · 115200 baud

原镜像的 initramfs 中，`petalinux` 账号密码为空且上次改密日为 0。系统在每次启动时从镜像恢复这一状态，因此每次初始登录都会要求改密。[AMD PetaLinux 登录行为](https://docs.amd.com/r/2025.2-English/ug1144-petalinux-tools-reference-guide/Login-Changes)

新镜像把 ttyPS0 的 SysV init 项设为 `agetty --autologin root`，方便执行需要加载内核模块的串口板测。追加的 initramfs 归档仅包含修改后的 `etc/inittab`，原始内核、基设备树、账号密码文件和 SSH 配置保留。构建后重新提取并逐字节核对 kernel 和 FDT，确认原 ramdisk 作为前缀完整保留。[AMD 串口自动登录选项](https://docs.amd.com/r/2025.2-English/ug1144-petalinux-tools-reference-guide/Steps-to-Enable-Serial-Auto-Login) · [Linux initramfs 格式](https://docs.kernel.org/driver-api/early-userspace/buffer-format.html)

SD 启动分区安装时先验证原 FIT，写入并校验新 FIT，再备份并替换。原 `BOOT.BIN`、`boot.scr` 和分区布局保留。系统重启与板卡复位后均确认自动登录，串口执行 `id` 返回 `uid=0(root)`，`tty` 返回 `/dev/ttyPS0`。[首次重启](raw/autologin-boot1.log) · [复位后核验](raw/autologin-recovery.log) · [板测后再次重启](raw/autologin-post-staging-reboot.log) · [板上安装](raw/autologin-blocks-install.log)

恢复原启动行为时，使用 SD 卡根目录的 `image.ub.pre-serial-autologin` 替换 `image.ub`。原 FIT 的 SHA-256 为 `7f3e5bc08706125bc3b694c82cc8305954d410ca24df62888e2b619e4521a13c`。[新镜像与校验](../../../artifacts/board/20261124-navigator-serial-autologin/SHA256SUMS) · [构建入口](../../../scripts/build/build_navigator_serial_autologin.py)
