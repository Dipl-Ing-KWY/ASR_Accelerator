set -eux
cd @GUEST@
profile="$HOME/issue9-kmod16-r2"
printf '46ddf8359eac09fc4cdd479e97c9910ca3966fc185f830d6428d4be025f3f177  %s\n' "$profile/asr_projection_exec.ko" | sha256sum -c -
cp "$profile"/asr_m6_control_generated.h "$profile"/asr_m6_joint_board_generated.h \
   "$profile"/asr_projection_full_replay_vectors_generated.h "$profile"/Makefile .
base="$HOME/navigator-sd-firstboot-r2/navigator-linux/build/tmp"
src="$base/work-shared/zynq-generic-7z020/kernel-source"
kernel="$base/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2"
obj="$kernel/linux-zynq_generic_7z020-standard-build"
cross="$kernel/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-"
printf '62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b  %s\n' "$src/drivers/dma/xilinx/xilinx_dma.c" | sha256sum -c -
sha256sum ./*.c ./*.h Makefile
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$cross" M="$PWD" W=1 modules
sha256sum asr_projection_exec.ko
