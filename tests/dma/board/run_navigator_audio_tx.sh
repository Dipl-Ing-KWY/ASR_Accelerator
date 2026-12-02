#!/bin/sh
# Run only in the board-maintenance shell with the AXI audio fixture isolated.
set -eu
[ "$#" -eq 1 ]
[ "$(id -u)" -eq 0 ]
[ "$(uname -m)" = armv7l ]
cd -- "$(dirname -- "$0")"

manager=/sys/class/fpga_manager/fpga0
overlays=/sys/kernel/config/device-tree/overlays
rx=$overlays/p9-audio-rx
tx=$overlays/p9-audio-tx
firmware=asr-p9-audio-tx-wav.bin
# The pinned live RX module captures 224 periods of 4096 signed 32-bit samples.
rx_capture_bytes=$((224 * 4096 * 4))

load_overlay() {
    mkdir "$1"
    cat "$2" >"$1/dtbo"
    grep -qx applied "$1/status"
}

load_mic() {
    insmod ./asr_mic_live_probe.ko enable=1
    test -c /dev/asr-mic-live
}

case "$1" in
    load)
        sha256sum -c SHA256SUMS
        test -d "$overlays"
        test ! -e "$rx"
        test ! -e "$tx"
        test ! -e "/lib/firmware/$firmware"
        test ! -e /sys/bus/platform/devices/40400000.dma
        test ! -e /sys/bus/platform/devices/40410000.dma
        test ! -e /sys/bus/platform/devices/40420000.dma
        test ! -d /sys/module/asr_mic_live_probe
        test ! -d /sys/module/asr_audio_tx
        if ps | grep -E '[s]erial_app|[a]sr-sherpa|[m]ic-live-stream'; then exit 4; fi
        if ! test -d /lib/firmware; then
            mkdir /lib/firmware
            touch .created-firmware-directory
        fi
        cp "$firmware" "/lib/firmware/$firmware"
        chmod 0600 "/lib/firmware/$firmware"
        echo 0 >"$manager/flags"
        echo "$firmware" >"$manager/firmware"
        grep -qx operating "$manager/state"
        load_overlay "$rx" navigator-mic-live-test.dtbo
        load_overlay "$tx" navigator-audio-tx-wav.dtbo
        for device in 40410000.dma 40420000.dma; do
            test "$(basename "$(readlink "/sys/bus/platform/devices/$device/driver")")" = xilinx-vdma
        done
        insmod ./asr_audio_tx.ko
        test -c /dev/asr-playback
        ;;
    normal)
        test -c /dev/asr-playback
        test ! -d capture
        mkdir capture
        cat /proc/interrupts >capture/interrupts-before.txt
        load_mic
        cut -d' ' -f1 /proc/uptime >capture/silence-start.txt
        cat /dev/asr-mic-live >capture/silence.s32
        cut -d' ' -f1 /proc/uptime >capture/silence-end.txt
        rmmod asr_mic_live_probe
        load_mic
        cat /dev/asr-mic-live >capture/playback.s32 &
        mic_pid=$!
        sleep 0.25
        play_status=0
        ./playback_fixed_wav fixed-stereo.wav >capture/normal.txt || play_status=$?
        mic_status=0
        wait "$mic_pid" || mic_status=$?
        cat capture/normal.txt
        rmmod asr_mic_live_probe
        test "$mic_status" -eq 0
        test "$(wc -c <capture/silence.s32)" -eq "$rx_capture_bytes"
        test "$(wc -c <capture/playback.s32)" -eq "$rx_capture_bytes"
        sha256sum capture/*.s32 >capture/full-capture-sha256.txt
        # Archive a fixed 262144-frame prefix for acoustic analysis and UART retrieval.
        dd if=capture/silence.s32 of=capture/silence.pcm bs=4096 count=256 2>/dev/null
        dd if=capture/playback.s32 of=capture/playback.pcm bs=4096 count=256 2>/dev/null
        test "$play_status" -eq 0
        cat /proc/interrupts >capture/interrupts-normal.txt
        sha256sum capture/*.pcm
        ;;
    cancel)
        test -c /dev/asr-playback
        test -s capture/normal.txt
        test ! -e capture/cancel.txt
        cancel_status=0
        ./playback_fixed_wav fixed-stereo.wav 900 >capture/cancel.txt || cancel_status=$?
        cat capture/cancel.txt
        test "$cancel_status" -eq 0
        retry_status=0
        ./playback_fixed_wav fixed-stereo.wav >capture/retry.txt || retry_status=$?
        cat capture/retry.txt
        test "$retry_status" -eq 0
        cat /proc/interrupts >capture/interrupts-after.txt
        ;;
    unload)
        # A quarantined DMA or unsynchronized capture retains the module.
        # Stop immediately on a failed unload and leave the overlay intact.
        if test -d /sys/module/asr_audio_tx; then rmmod asr_audio_tx; fi
        if test -d /sys/module/asr_mic_live_probe; then rmmod asr_mic_live_probe; fi
        if test -d "$tx"; then rmdir "$tx"; fi
        if test -d "$rx"; then rmdir "$rx"; fi
        rm -f "/lib/firmware/$firmware"
        if test -f .created-firmware-directory; then
            rmdir /lib/firmware
            rm .created-firmware-directory
        fi
        ;;
    *) exit 2 ;;
esac
