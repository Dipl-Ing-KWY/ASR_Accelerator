#!/bin/sh
# Same-boot TTS serial qualification. COM3 is the application UART only after
# the existing P8 handoff, and the USB maintenance console remains available.
set -eu

bundle=/tmp/p9_serial_voice
state=$bundle/uart-state
handoff=/tmp/p8_navigator_warm/handoff.sh
handoff_state=/tmp/p8_navigator_warm/handoff
prepared=/run/asr-lab-v1/prepared.boot-id
console=/sys/class/tty/ttyPS0/console
profile=$bundle/profiles/huayan-x-low/profile.t2.json
app=$bundle/navigator_tts_serial
system_runtime=/run/media/mmcblk0p1/p1-003-smoke/runtime

die() { printf '%s\n' "$*" >&2; exit 1; }

test "$(id -u)" = 0 || die 'Run from the root maintenance shell.'
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 || die 'Kernel does not match the TTS kit.'

is_app() {
    test -r "$state/pid" || return 1
    pid=$(cat "$state/pid")
    case "$pid" in ''|*[!0-9]*) return 1 ;; esac
    expected_exe=$(readlink -f "$app") || return 1
    test "$(readlink "/proc/$pid/exe" 2>/dev/null || :)" = "$expected_exe"
}

need_usb() {
    test "$(tty 2>/dev/null || :)" = /dev/ttyGS0 || die 'Use the independent USB maintenance console.'
    test "$(cat /sys/class/udc/ci_hdrc.0/state)" = configured || die 'USB maintenance is disconnected.'
    test "$(cat "$prepared")" = "$(cat /proc/sys/kernel/random/boot_id)" || die 'Run the same-boot P8 prepare step.'
}

case "${1-}" in
    start)
        test "$#" -eq 1
        need_usb
        test -x "$app" && test -r "$handoff" && test -r "$profile"
        test "$(cat "$console")" = Y && test ! -e "$handoff_state" || die 'Restore the existing UART owner first.'
        test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec
        test ! -d /sys/module/asr_audio_tx && test ! -d /sys/module/asr_mic_live_probe
        for device in 40400000.dma 40410000.dma 40420000.dma; do
            test ! -e "/sys/bus/platform/devices/$device" || die 'An audio or projection device is already loaded.'
        done
        for overlay in p9-audio-tx p9-audio-rx; do
            test ! -e "/sys/kernel/config/device-tree/overlays/$overlay"
        done
        test ! -e /lib/firmware/asr-p9-audio-tx-wav.bin
        (cd "$bundle" && sha256sum -c VOICE_SERIAL_SHA256SUMS)
        printf '%s  %s\n' 33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 \
            "$system_runtime/libonnxruntime.so" | sha256sum -c
        set -- --navigator-uart "$profile"
        if test -f "$bundle/.unified-voice"; then
            test -x /tmp/p8_navigator_warm/asr-sherpa-hybrid || die 'Missing staged ASR recognizer.'
            printf '%s  %s\n' \
                68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a /run/media/mmcblk0p1/p1-003-smoke/model.int8.onnx \
                6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd /run/media/mmcblk0p1/p1-003-smoke/tokens.txt \
                | sha256sum -c
            set -- "$@" --voice-bundle "$bundle"
        fi
        mkdir "$state"
        sh "$bundle/run_navigator_audio_tx.sh" load
        sh "$handoff" release
        export LD_LIBRARY_PATH="$bundle:$system_runtime"
        setsid "$app" "$@" </dev/null >"$state/stdout" 2>"$state/stderr" &
        printf '%s\n' "$!" > "$state/pid"
        sleep 1
        is_app || die "TTS service failed to start. See $state/stderr from USB maintenance."
        printf 'P9_TTS_SERIAL_STARTED pid=%s\n' "$pid"
        ;;
    status)
        test "$#" -eq 1
        if is_app; then printf 'P9_TTS_SERIAL_RUNNING pid=%s\n' "$pid"; else echo P9_TTS_SERIAL_STOPPED; fi
        printf 'ttyPS0_console=%s\n' "$(cat "$console")"
        ;;
    restore)
        test "$#" -eq 2 && test "$2" = --host-tx-stopped || die 'Close the PC connection before restore.'
        need_usb
        test -d "$state" || die 'No TTS UART ownership record.'
        if is_app; then
            kill -TERM "$pid"
            for attempt in 1 2 3 4 5 6 7 8 9 10; do
                is_app || break
                sleep 1
            done
            if is_app; then die 'The accepted playback is still draining. Restore after it finishes.'; fi
        fi
        sh "$bundle/run_navigator_audio_tx.sh" unload
        if test -d "$handoff_state"; then
            sh "$handoff" restore-confirmed-host-tx-stopped
            record=$(mktemp -d "$bundle/restored.XXXXXX")
            mv "$handoff_state" "$state" "$record/"
        else
            test "$(cat "$console")" = Y
            record=$(mktemp -d "$bundle/restored.XXXXXX")
            mv "$state" "$record/"
        fi
        echo P9_TTS_SERIAL_RESTORED
        ;;
    *) die 'Usage: navigator_tts_serial_lab.sh {start|status|restore --host-tx-stopped}' ;;
esac
