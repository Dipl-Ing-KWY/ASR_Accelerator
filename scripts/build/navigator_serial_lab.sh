#!/bin/sh
# Reversible same-boot Navigator UART lab. Never writes to the SD bundle.
set -eu

BUNDLE=/run/media/mmcblk0p1/asr-lab-v1
BASE=/tmp/p8_navigator_warm
RUN=/run/asr-lab-v1
KERNEL=6.12.40-xilinx-g31626ef92ff1
OVERLAY=/sys/kernel/config/device-tree/overlays/asr-lab-v1-usb
GADGET=/sys/kernel/config/usb_gadget/asr_lab_v1
UDC=ci_hdrc.0
CONSOLE=/sys/class/tty/ttyPS0/console

die() {
    echo "navigator_serial_lab: $*" >&2
    exit 1
}

need_root() {
    test "$(id -u)" = 0 || die "run as root"
    test "$(uname -r)" = "$KERNEL" || die "unsupported kernel: $(uname -r)"
}

need_tty() {
    expected=$1
    actual=$(tty 2>/dev/null || :)
    test "$actual" = "$expected" || die "run this action from $expected (current: $actual)"
}

boot_id() {
    cat /proc/sys/kernel/random/boot_id
}

check_manifest() {
    test -d "$BUNDLE" || die "bundle directory missing: $BUNDLE"
    test -f "$BUNDLE/SHA256SUMS" || die "SHA256SUMS missing"
    # Accept only the seven named bundle entries. This keeps sha256sum -c
    # from following a manifest path outside the removable-media directory.
    awk '
      BEGIN {
        names["acm-modules.tgz"] = 1
        names["usb-maintenance.dts"] = 1
        names["board-audio.tgz"] = 1
        names["helpers.tgz"] = 1
        names["serial-app.tgz"] = 1
        names["handoff.sh"] = 1
        names["navigator_serial_lab.sh"] = 1
      }
      NF != 2 || length($1) != 64 || $1 !~ /^[0-9a-f]+$/ || !($2 in names) || seen[$2]++ { exit 1 }
      END { if (NR != 7) exit 1 }
    ' "$BUNDLE/SHA256SUMS" || die "invalid SHA256SUMS entry set"
    (
        cd "$BUNDLE"
        sha256sum -c SHA256SUMS
    ) || die "bundle hash verification failed; no board changes made"
}

log() {
    mkdir -p "$RUN"
    printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo UTC)" "$*" >> "$RUN/actions.log"
}

safe_tar_list() {
    archive=$1
    shift
    actual=$(tar -tzf "$archive") || die "cannot list $archive"
    for path in $actual; do
        case "$path" in
            /*|../*|*/../*|*/..|.|./*) die "unsafe archive member in $archive: $path" ;;
        esac
        found=0
        for allowed in "$@"; do
            test "$path" = "$allowed" && found=1
        done
        test "$found" -eq 1 || die "unexpected archive member in $archive: $path"
    done
}

stage_one() {
    source=$1
    destination=$2
    if [ -e "$destination" ]; then
        cmp -s "$source" "$destination" || die "staged file differs; preserving existing data: $destination"
    else
        cp -p "$source" "$destination"
    fi
}

stage_assets() {
    umask 077
    mkdir -p "$BASE/runs"
    work=$(mktemp -d /tmp/asr-lab-v1-stage.XXXXXX) || die "cannot create staging workspace"
    case "$work" in /tmp/asr-lab-v1-stage.*) ;; *) die "unsafe temporary path" ;; esac
    trap 'case "${work-}" in /tmp/asr-lab-v1-stage.*) rm -rf "$work" ;; esac' EXIT HUP INT TERM

    safe_tar_list "$BUNDLE/board-audio.tgz" SHA256SUMS asr-navigator-mic-16x16.bin array16.dtbo mic.dtbo asr-sherpa-hybrid mic-live-stream asr_mic_live_probe.ko
    safe_tar_list "$BUNDLE/helpers.tgz" run_navigator_console_capture.sh run_navigator_serial_helper.sh serial_navigator_finite_pty.json
    safe_tar_list "$BUNDLE/serial-app.tgz" serial_app
    safe_tar_list "$BUNDLE/acm-modules.tgz" u_serial.ko usb_f_acm.ko

    mkdir "$work/audio" "$work/helpers" "$work/app" "$work/modules"
    tar -xzf "$BUNDLE/board-audio.tgz" -C "$work/audio"
    tar -xzf "$BUNDLE/helpers.tgz" -C "$work/helpers"
    tar -xzf "$BUNDLE/serial-app.tgz" -C "$work/app"
    tar -xzf "$BUNDLE/acm-modules.tgz" -C "$work/modules"
    (cd "$work/audio" && sha256sum -c SHA256SUMS) || die "audio archive inner hash check failed"

    for file in SHA256SUMS asr-navigator-mic-16x16.bin array16.dtbo mic.dtbo asr-sherpa-hybrid mic-live-stream asr_mic_live_probe.ko; do
        stage_one "$work/audio/$file" "$BASE/$file"
    done
    for file in run_navigator_console_capture.sh run_navigator_serial_helper.sh serial_navigator_finite_pty.json; do
        stage_one "$work/helpers/$file" "$BASE/$file"
    done
    stage_one "$work/app/serial_app" "$BASE/serial_app"
    stage_one "$work/modules/u_serial.ko" "$BASE/u_serial.ko"
    stage_one "$work/modules/usb_f_acm.ko" "$BASE/usb_f_acm.ko"
    stage_one "$BUNDLE/handoff.sh" "$BASE/handoff.sh"
    chmod 755 "$BASE/serial_app" "$BASE/run_navigator_console_capture.sh" "$BASE/run_navigator_serial_helper.sh" \
        "$BASE/asr-sherpa-hybrid" "$BASE/mic-live-stream"
    for file in serial_app run_navigator_console_capture.sh run_navigator_serial_helper.sh asr-sherpa-hybrid mic-live-stream; do
        test -x "$BASE/$file" || die "staged executable missing: $file"
    done
    log "staged assets in $BASE; prior runs retained"
}

setup_configfs() {
    if ! grep -qs ' /sys/kernel/config configfs ' /proc/mounts; then
        mount -t configfs configfs /sys/kernel/config
    fi
    modprobe libcomposite
    test -d /sys/kernel/config/usb_gadget || die "USB gadget configfs unavailable"
}

apply_usb_overlay() {
    test -d /sys/kernel/config/device-tree/overlays || die "device-tree overlay configfs unavailable"
    if [ -e "$OVERLAY" ]; then
        test -r "$OVERLAY/status" || die "USB overlay exists without status; leaving it untouched"
        status=$(cat "$OVERLAY/status")
        test "$status" = applied || die "USB overlay state is '$status'; leaving it untouched (do not remove after ULPI failure)"
        return
    fi
    command -v dtc >/dev/null 2>&1 || die "dtc unavailable; USB overlay not applied"
    dtbo=$(mktemp /tmp/asr-lab-v1-usb.XXXXXX) || die "cannot create temporary DTBO"
    if ! dtc -@ -I dts -O dtb -o "$dtbo" "$BUNDLE/usb-maintenance.dts"; then
        rm -f "$dtbo"
        die "USB overlay compilation failed"
    fi
    if ! mkdir "$OVERLAY"; then
        rm -f "$dtbo"
        die "cannot create USB overlay node"
    fi
    # Writing the DTBO is the commit. A failed ULPI probe leaves this node in
    # place by design; retry requires inspection and never removes/reprobes it.
    if ! cat "$dtbo" > "$OVERLAY/dtbo"; then
        rm -f "$dtbo"
        die "USB overlay apply failed; node retained for diagnosis"
    fi
    rm -f "$dtbo"
    test "$(cat "$OVERLAY/status")" = applied || die "USB overlay did not reach applied state; node retained"
    log "USB device-tree overlay applied; overlay removal is prohibited"
}

setup_acm_gadget() {
    if ! grep -q '^u_serial ' /proc/modules; then insmod "$BASE/u_serial.ko"; fi
    if ! grep -q '^usb_f_acm ' /proc/modules; then insmod "$BASE/usb_f_acm.ko"; fi
    test -d "/sys/class/udc/$UDC" || die "USB controller $UDC did not probe; overlay retained"
    if [ -e "$GADGET" ]; then
        test "$(cat "$GADGET/idVendor" 2>/dev/null || :)" = 0x1d6b || die "existing gadget is partial or foreign; leaving it untouched"
        test "$(cat "$GADGET/idProduct" 2>/dev/null || :)" = 0x0104 || die "existing gadget is partial or foreign; leaving it untouched"
        test -L "$GADGET/configs/c.1/acm.usb0" || die "existing gadget has no expected ACM link; leaving it untouched"
    else
        mkdir "$GADGET"
        echo 0x1d6b > "$GADGET/idVendor"
        echo 0x0104 > "$GADGET/idProduct"
        mkdir "$GADGET/strings/0x409"
        echo P8NAV-MAINT-01 > "$GADGET/strings/0x409/serialnumber"
        echo ASR-lab > "$GADGET/strings/0x409/manufacturer"
        echo Navigator-Maintenance > "$GADGET/strings/0x409/product"
        mkdir "$GADGET/configs/c.1"
        mkdir "$GADGET/functions/acm.usb0"
        ln -s "$GADGET/functions/acm.usb0" "$GADGET/configs/c.1/acm.usb0"
    fi
    bound=$(cat "$GADGET/UDC" 2>/dev/null || :)
    if [ -z "$bound" ]; then echo "$UDC" > "$GADGET/UDC"; else test "$bound" = "$UDC" || die "gadget bound to unexpected UDC: $bound"; fi
    test -c /dev/ttyGS0 || die "ACM gadget did not create /dev/ttyGS0"
}

setup_maintenance_shell() {
    if [ -s "$RUN/maintenance.pid" ]; then
        pid=$(cat "$RUN/maintenance.pid")
        case "$pid" in ''|*[!0-9]*) die "invalid maintenance PID" ;; esac
        kill -0 "$pid" 2>/dev/null && return 0
    fi
    setsid /bin/sh -c 'exec /bin/sh -i </dev/ttyGS0 >/dev/ttyGS0 2>&1' \
        </dev/null >>"$RUN/maintenance.log" 2>&1 &
    printf '%s\n' "$!" > "$RUN/maintenance.pid"
}

setup_audio() {
    (cd "$BASE" && sha256sum -c SHA256SUMS) || die "staged audio assets changed"
    overlays=/sys/kernel/config/device-tree/overlays
    manager=/sys/class/fpga_manager/fpga0
    firmware=asr-navigator-mic-16x16.bin
    target=/lib/firmware/asr/$firmware
    if [ ! -e "$overlays/asr-projection-joint" ] && [ ! -e "$overlays/asr-mic-live" ]; then
        test ! -e /sys/bus/platform/devices/40400000.dma && test ! -e /sys/bus/platform/devices/40410000.dma ||
            die "unexpected audio or projection platform devices"
        mkdir -p /lib/firmware/asr
        stage_one "$BASE/$firmware" "$target"
        echo 0 > "$manager/flags"
        echo "asr/$firmware" > "$manager/firmware"
        grep -qx operating "$manager/state"
        mkdir "$overlays/asr-projection-joint"
        cat "$BASE/array16.dtbo" > "$overlays/asr-projection-joint/dtbo"
        mkdir "$overlays/asr-mic-live"
        cat "$BASE/mic.dtbo" > "$overlays/asr-mic-live/dtbo"
        printf '%s\n' "$(boot_id)" > "$RUN/audio.boot-id"
    fi
    test -f "$RUN/audio.boot-id" && test "$(cat "$RUN/audio.boot-id")" = "$(boot_id)" ||
        die "unknown or partially applied audio setup; retaining overlays"
    cmp -s "$BASE/$firmware" "$target" || die "staged FPGA firmware changed"
    grep -qx operating "$manager/state"
    grep -qx applied "$overlays/asr-projection-joint/status"
    grep -qx applied "$overlays/asr-mic-live/status"
    test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma ||
        die "audio DMA provider not bound"
}

prepare() {
    need_root
    need_tty /dev/ttyPS0
    check_manifest
    mkdir -p "$RUN"
    log "prepare requested on ttyPS0"
    test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec || die "active ASR device exists"
    stage_assets
    setup_configfs
    apply_usb_overlay
    setup_acm_gadget
    setup_maintenance_shell
    printf '%s\n' "$(boot_id)" > "$RUN/prepared.boot-id"
    printf '%s\n' P8_USB_ACM_READY
    printf '%s\n' "UDC=$UDC state=$(cat "/sys/class/udc/$UDC/state") ttyGS0=$(test -c /dev/ttyGS0 && echo present)"
    printf '%s\n' "Console remains $(cat "$CONSOLE"); no UART handoff performed."
    log "prepare complete; ttyPS0 console unchanged"
}

app_is_running() {
    pid=$1
    case "$pid" in ''|*[!0-9]*) return 1 ;; esac
    kill -0 "$pid" 2>/dev/null || return 1
    exe=$(readlink "/proc/$pid/exe" 2>/dev/null || :)
    test "$exe" = "$(readlink -f "$BASE/serial_app")"
}

find_app_processes() {
    expected_app=$(readlink -f "$BASE/serial_app")
    for path in /proc/[0-9]*/exe; do
        exe=$(readlink "$path" 2>/dev/null || :)
        if [ "$exe" = "$expected_app" ]; then printf '%s\n' "${path#/proc/}" | sed 's,/exe$,,'; fi
    done
}

warm_is_running() {
    test -s "$1/pid" && test -s "$1/start-tick" || return 1
    warm_pid=$(cat "$1/pid")
    case "$warm_pid" in ''|*[!0-9]*) return 1 ;; esac
    test "$(readlink "/proc/$warm_pid/exe" 2>/dev/null || :)" = "$(readlink -f "$BASE/asr-sherpa-hybrid")" &&
        test "$(awk '{print $22}' "/proc/$warm_pid/stat" 2>/dev/null || :)" = "$(cat "$1/start-tick")"
}

warm_snapshot() {
    phase=$1
    mic=absent
    test ! -e /dev/asr-mic-live || mic=present
    irq=$(awk '$1 == "64:" {print $2 + $3; found=1} END {if (!found) print "absent"}' /proc/interrupts)
    starts=$(dmesg | awk '/ASR_MIC START/ {n++} END {print n+0}')
    tick=-
    if [ "$warm_pid" != - ]; then tick=$(awk '{print $22}' "/proc/$warm_pid/stat"); fi
    printf 'phase=%s pid=%s start_tick=%s mic=%s hp1_irq=%s mic_start_count=%s\n' "$phase" "$warm_pid" "$tick" "$mic" "$irq" "$starts"
}

stop_warm() {
    test -s "$RUN/warm.dir" || return 0
    warm_dir=$(cat "$RUN/warm.dir")
    case "$warm_dir" in "$RUN"/warm.*) ;; *) die "invalid warm process directory" ;; esac
    if warm_is_running "$warm_dir"; then
        kill -TERM "$warm_pid"
        for attempt in 1 2 3 4 5; do
            warm_is_running "$warm_dir" || break
            sleep 1
        done
        warm_is_running "$warm_dir" && die "recognizer did not exit"
    fi
    rm -f "$RUN/warm.dir"
}

start_warm() {
    test ! -e "$RUN/warm.dir" || die "existing warm service state; restore before restarting"
    model_dir=/run/media/mmcblk0p1/p1-003-smoke
    printf '%s  %s\n' \
        68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model_dir/model.int8.onnx" \
        6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$model_dir/tokens.txt" \
        33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$LD_LIBRARY_PATH/libonnxruntime.so" \
        | sha256sum -c || die "recognizer assets changed"
    warm_dir=$(mktemp -d "$RUN/warm.XXXXXX") || die "cannot allocate private recognizer directory"
    printf '%s\n' "$warm_dir" > "$RUN/warm.dir"
    export ASR_WARM_SOCKET="$warm_dir/recognizer.sock" ASR_WARM_RESIDENT_LOG="$warm_dir/warm.log"
    export ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2
    warm_pid=-
    warm_snapshot before > "$warm_dir/warm-idle.log"
    printf 'P8_WARM_LOADING log=%s\n' "$ASR_WARM_RESIDENT_LOG"
    setsid "$BASE/asr-sherpa-hybrid" --warm-server "$model_dir/model.int8.onnx" "$model_dir/tokens.txt" \
        "$ASR_WARM_SOCKET" </dev/null >/dev/null 2>"$ASR_WARM_RESIDENT_LOG" &
    warm_pid=$!
    printf '%s\n' "$warm_pid" > "$warm_dir/pid"
    if ! awk '{print $22}' "/proc/$warm_pid/stat" > "$warm_dir/start-tick"; then
        stop_warm
        die "recognizer exited during startup; see $ASR_WARM_RESIDENT_LOG"
    fi
    deadline=$(($(cut -d. -f1 /proc/uptime) + 90))
    while kill -0 "$warm_pid" 2>/dev/null && [ "$(cut -d. -f1 /proc/uptime)" -lt "$deadline" ]; do
        if test -S "$ASR_WARM_SOCKET" && grep -q '^ASR_WARM_READY ' "$ASR_WARM_RESIDENT_LOG" && warm_is_running "$warm_dir"; then
            warm_snapshot ready >> "$warm_dir/warm-idle.log"
            capture_states=$(sed 's/^phase=[^ ]* pid=[^ ]* start_tick=[^ ]* //' "$warm_dir/warm-idle.log" | sort -u)
            case "$capture_states" in "mic=absent hp1_irq=$irq mic_start_count=$starts") ;; *)
                stop_warm
                die "microphone state or DMA evidence changed during preload"
                ;;
            esac
            if ! grep -E '^(VmRSS|VmHWM|Threads):' "/proc/$warm_pid/status" > "$warm_dir/loaded-resource.log"; then
                stop_warm
                die "recognizer exited before UART handoff; see $ASR_WARM_RESIDENT_LOG"
            fi
            printf 'FDs: %s\n' "$(ls "/proc/$warm_pid/fd" | wc -l)" >> "$warm_dir/loaded-resource.log"
            printf 'P8_WARM_READY pid=%s dir=%s\n' "$warm_pid" "$warm_dir"
            return 0
        fi
        sleep 0.1
    done
    stop_warm
    die "recognizer preload failed or timed out; see $ASR_WARM_RESIDENT_LOG"
}

start_app() {
    need_root
    need_tty /dev/ttyGS0
    check_manifest
    test "$(cat /sys/class/udc/$UDC/state 2>/dev/null || :)" = configured || die "USB ACM is not configured by the host"
    test -f "$RUN/prepared.boot-id" && test "$(cat "$RUN/prepared.boot-id")" = "$(boot_id)" || die "run prepare from ttyPS0 in this boot first"
    test -x "$BASE/serial_app" && test -r "$BASE/serial_navigator_finite_pty.json" || die "app assets are not staged"
    if [ -s "$RUN/app.pid" ]; then
        pid=$(cat "$RUN/app.pid")
        if app_is_running "$pid"; then
            echo "P8_APP_ALREADY_RUNNING pid=$pid"
            return 0
        fi
        kill -0 "$pid" 2>/dev/null && die "stored app PID now belongs to another process; refusing duplicate start"
    fi
    other=$(find_app_processes)
    test -z "$other" || die "untracked serial app process found: $other"
    test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec || die "active ASR device exists"
    test -x "$BASE/run_navigator_serial_helper.sh" && test -x "$BASE/run_navigator_console_capture.sh" || die "helper assets are not executable"
    mkdir -p "$BASE/runs" "$RUN"
    setup_audio
    export LD_LIBRARY_PATH=/run/media/mmcblk0p1/p1-003-smoke/runtime
    test -r "$LD_LIBRARY_PATH/libstdc++.so.6" && test -r "$LD_LIBRARY_PATH/libonnxruntime.so" ||
        die "board runtime libraries are missing"
    out=$(mktemp "$BASE/serial.stdout.XXXXXX") || die "cannot create serial log"
    err=$(mktemp "$BASE/serial.stderr.XXXXXX") || die "cannot create serial log"
    start_warm
    if ! sh "$BASE/handoff.sh" release; then
        stop_warm
        die "console handoff failed; no app started"
    fi
    setsid "$BASE/serial_app" --mic-uart-lab "$BASE/serial_navigator_finite_pty.json" \
        </dev/null >"$out" 2>"$err" &
    pid=$!
    printf '%s\n' "$pid" > "$RUN/app.pid"
    printf '%s\n' "$out" > "$RUN/app.stdout"
    printf '%s\n' "$err" > "$RUN/app.stderr"
    printf '%s\n' "$(boot_id)" > "$RUN/app.boot-id"
    sleep 1
    if ! app_is_running "$pid"; then
        stop_warm
        echo "app exited after UART release; logs: $out $err" >&2
        log "app failed after console release; console remains released, logs $out $err"
        exit 1
    fi
    printf '%s\n' "P8_APP_STARTED pid=$pid stdout=$out stderr=$err"
    log "app started pid=$pid"
}

status() {
    printf 'boot_id=%s\n' "$(boot_id)"
    printf 'current_tty=%s\n' "$(tty 2>/dev/null || echo none)"
    printf 'ttyPS0_console=%s\n' "$(cat "$CONSOLE" 2>/dev/null || echo unavailable)"
    printf 'udc=%s\n' "$(cat "/sys/class/udc/$UDC/state" 2>/dev/null || echo unavailable)"
    printf 'ttyGS0=%s\n' "$(test -c /dev/ttyGS0 && echo present || echo absent)"
    printf 'usb_overlay=%s\n' "$(cat "$OVERLAY/status" 2>/dev/null || echo absent)"
    printf 'asr_mic_device=%s\n' "$(test -e /dev/asr-mic-live && echo present || echo absent)"
    printf 'asr_projection_device=%s\n' "$(test -e /dev/asr-projection-exec && echo present || echo absent)"
    if [ -s "$RUN/app.pid" ]; then
        pid=$(cat "$RUN/app.pid")
        if app_is_running "$pid"; then echo "app=running pid=$pid"
        else echo "app=stopped_or_pid_mismatch pid=$pid"; fi
        test ! -r "$RUN/app.stderr" || printf 'app_stderr=%s\n' "$(cat "$RUN/app.stderr")"
    else
        echo app=not-started
    fi
    if [ -f "$RUN/prepared.boot-id" ]; then echo "prepared_boot_id=$(cat "$RUN/prepared.boot-id")"; else echo prepared=no; fi
    if [ -s "$RUN/warm.dir" ]; then
        warm_dir=$(cat "$RUN/warm.dir")
        if warm_is_running "$warm_dir"; then echo "warm=ready pid=$warm_pid dir=$warm_dir"
        else echo "warm=stopped dir=$warm_dir"; fi
    fi
}

restore() {
    need_root
    need_tty /dev/ttyGS0
    test "$#" -eq 1 && test "$1" = --host-tx-stopped || die "usage: $0 restore --host-tx-stopped (confirm PC TX is stopped)"
    check_manifest
    test -f "$RUN/prepared.boot-id" && test "$(cat "$RUN/prepared.boot-id")" = "$(boot_id)" || die "no same-boot prepare state"
    test "$(cat /sys/class/udc/$UDC/state 2>/dev/null || :)" = configured || die "maintenance USB is not configured"
    test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec || die "active ASR device exists; let capture finish first"
    if [ -s "$RUN/app.pid" ]; then
        pid=$(cat "$RUN/app.pid")
        if app_is_running "$pid"; then
            kill -TERM "$pid"
            for attempt in 1 2 3 4 5 6 7 8; do
                app_is_running "$pid" || break
                sleep 1
            done
            app_is_running "$pid" && die "app is draining; wait and retry restore"
        else
            kill -0 "$pid" 2>/dev/null && die "stored app PID belongs to another process"
        fi
    fi
    other=$(find_app_processes)
    test -z "$other" || die "serial app process still exists: $other"
    stop_warm
    if test "$(cat "$CONSOLE")" = Y && test ! -e "$BASE/handoff"; then
        rm -f "$RUN/app.pid"
        echo P8_UART_CONSOLE_ALREADY_RESTORED
        return 0
    fi
    sh "$BASE/handoff.sh" restore-confirmed-host-tx-stopped
    record=$(mktemp -d "$BASE/restored-handoff.XXXXXX")
    mv "$BASE/handoff" "$record/"
    rm -f "$RUN/app.pid"
    log "console restored after explicit host TX stop; USB overlay and gadget retained"
}

test "$#" -ge 1 || die "usage: $0 {prepare|start|status|restore [--host-tx-stopped]}"
action=$1
shift
case "$action" in
    prepare) test "$#" -eq 0 || die "prepare takes no arguments"; prepare ;;
    start) test "$#" -eq 0 || die "start takes no arguments"; start_app ;;
    status) test "$#" -eq 0 || die "status takes no arguments"; status ;;
    restore) restore "$@" ;;
    *) die "unknown action: $action" ;;
esac
