#!/bin/sh
# Run the local half-duplex qualification with the matched E-tag firmware loaded.
set -eu
test "$#" -eq 3
bundle=$1
evidence=$2
cycles=$3
case "$bundle:$evidence" in /tmp/*:/tmp/*) ;; *) exit 2 ;; esac
case "$cycles" in 1|2) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
test -c /dev/asr-playback
test ! -e /dev/asr-mic-live
test ! -e /dev/asr-projection-exec
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/p9-audio-tx/status
grep -qx applied /sys/kernel/config/device-tree/overlays/p9-audio-rx/status
(cd "$bundle" && sha256sum -c VOICE_SHA256SUMS)
lib=/run/media/mmcblk0p1/p1-003-smoke/runtime
export LD_LIBRARY_PATH="$bundle:$lib"
exec "$bundle/navigator_voice_lab" "$bundle" "$evidence" "$cycles"
