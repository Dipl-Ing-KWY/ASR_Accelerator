set -euo pipefail
base="$HOME/navigator-sd-firstboot-r2/navigator-linux/build/tmp"
src="$base/work-shared/zynq-generic-7z020/kernel-source"
kernel="$base/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2"
obj="$kernel/linux-zynq_generic_7z020-standard-build"
cross="$kernel/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-"
in="$HOME/p3-002-work/u1-exact-20261201/input"
out="$HOME/p3-002-work/u1-exact-20261201/output"
cd "$in"
sha256sum asr_m6_control_generated.h asr_m6_joint_board_generated.h asr_projection_full_replay_vectors_generated.h control_profile.json
profile_sha=$(sha256sum control_profile.json | cut -d' ' -f1)
grep -Fq "ASR_M6_PROFILE_SHA256 \"$profile_sha\"" asr_m6_control_generated.h
grep -Fq "ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256 \"$profile_sha\"" asr_projection_full_replay_vectors_generated.h
cp -- *.c *.h "$out/"
printf 'obj-m := asr_projection_exec.o\nccflags-y += -I$(src)\n' > "$out/Makefile"
cd "$out"
printf 'command: make -C %s O=%s ARCH=arm CROSS_COMPILE=%s M=%s W=1 modules\n' "$src" "$obj" "$cross" "$out"
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$cross" M="$out" W=1 modules 2>&1 | tee kbuild.log
sha256sum asr_projection_exec.ko | tee build_hashes.sha256
