#!/bin/sh
# Reversible, same-boot trial. Run only from the independent USB maintenance shell.
set -eu
test "$#" -eq 1
test "$(id -u)" = 0
test "$(tty)" = /dev/ttyGS0
test "$(cat /sys/class/udc/ci_hdrc.0/state)" = configured
base=/tmp/p8_navigator_finite
state=$base/handoff
console=/sys/class/tty/ttyPS0/console
inittab=/etc/inittab
tty_dir=/dev/ttyPS0

tty_tasks() {
    for f in /proc/[0-9]*/stat; do
        line=$(cat "$f" 2>/dev/null) || continue
        set -- ${line##*) }
        # Linux tty_nr encodes the char device 253:0 as 64768 on this target.
        if [ "${5-}" = 64768 ]; then
            pid=${f#/proc/}; printf '%s\n' "${pid%/stat}"
        fi
    done
}

serial_holders() {
    expected=$(stat -c '%t:%T' "$tty_dir")
    for f in /proc/[0-9]*/fd/[0-9]*; do
        dest=$(readlink "$f" 2>/dev/null) || continue
        case "$dest" in
            /dev/console|/dev/tty|/dev/ttyPS0) printf '%s %s\n' "$f" "$dest" ;;
            /dev/*)
                if [ -c "$f" ] && [ "$(stat -L -c '%t:%T' "$f" 2>/dev/null || :)" = "$expected" ]; then
                    printf '%s %s\n' "$f" "$dest"
                fi ;;
        esac
    done
}

restore() {
    test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec
    test -f "$state/inittab.original" && test -f "$state/stty.original"
    test "$(cat "$state/boot-id")" = "$(cat /proc/sys/kernel/random/boot_id)"
    test -z "$(tty_tasks)"
    holders=$(serial_holders)
    if [ -n "$holders" ]; then printf '%s\n' "$holders" >&2; return 1; fi
    # The host has stopped transmitting and the application has closed its UART.
    stty -F "$tty_dir" "$(cat "$state/stty.original")"
    if [ "$(cat "$console")" = N ]; then echo 1 > "$console"; fi
    test "$(cat "$console")" = Y
    cp -p "$state/inittab.original" /etc/inittab.p8-tmp
    mv /etc/inittab.p8-tmp "$inittab"
    cmp "$state/inittab.original" "$inittab"
    /sbin/telinit q
    echo P8_UART_CONSOLE_RESTORED
}

case "$1" in
    release)
        test "$(cat "$console")" = Y
        test "$(stat -c '%t:%T' "$tty_dir")" = fd:0
        test "$(grep -c '^PS0:12345:respawn:.*ttyrun ttyPS0 .*agetty' "$inittab")" -eq 1
        test "$(grep -c '^[^#].*ttyPS0' "$inittab")" -eq 1
        if [ -d /etc/inittab.d ]; then
            ! grep -r 'ttyPS0' /etc/inittab.d
        fi
        test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec
        umask 077
        mkdir "$state"
        cp -p "$inittab" "$state/inittab.original"
        cat /proc/sys/kernel/random/boot_id > "$state/boot-id"
        stty -F "$tty_dir" -g > "$state/stty.original"
        sed '/^PS0:12345:respawn:.*ttyrun ttyPS0 .*agetty/s/^/# P8 lab: /' \
            "$state/inittab.original" > /etc/inittab.p8-tmp
        chmod 644 /etc/inittab.p8-tmp
        mv /etc/inittab.p8-tmp "$inittab"
        /sbin/telinit q
        sleep 2
        pids=$(tty_tasks)
        if [ -n "$pids" ]; then
            # Only tasks whose controlling terminal is the released PS UART.
            for pid in $pids; do kill -HUP "$pid" 2>/dev/null || :; done
            sleep 2
        fi
        test -z "$(tty_tasks)"
        holders=$(serial_holders)
        if [ -n "$holders" ]; then printf '%s\n' "$holders" >&2; exit 1; fi
        echo 0 > "$console"
        test "$(cat "$console")" = N
        ! grep -q '^ttyPS0 ' /proc/consoles
        if ( : < /dev/console ) 2>/dev/null; then
            echo 'Unexpected /dev/console route after UART release' >&2
            exit 1
        fi
        echo P8_UART_EXCLUSIVE_READY
        ;;
    restore-confirmed-host-tx-stopped) restore ;;
    *) exit 2 ;;
esac
