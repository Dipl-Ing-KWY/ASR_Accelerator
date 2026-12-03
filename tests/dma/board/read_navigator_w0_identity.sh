#!/bin/sh
# After image/FCLK/reset/ownership preflight only. No CONTROL or data accesses.
set -eu
case "${1:-}" in
--verified-volatile-w0)
    [ "$#" -eq 1 ]
    [ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ]
    [ "$(uname -m)" = armv7l ]
    sh "$(dirname "$0")/check_navigator_t5_fclk100.sh" --w0-clock-only >&2
    grep -qx operating /sys/class/fpga_manager/fpga0/state
    echo 'd57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e  /sys/firmware/fdt' | sha256sum -c - >&2
    overlays=/sys/kernel/config/device-tree/overlays
    [ -d "$overlays" ] && [ -z "$(ls -A "$overlays")" ] || exit 1
    ;;
--check-log)
    [ "$#" -eq 2 ]
    exec 3<"$2"
    ;;
*) echo 'select --check-log FILE or --verified-volatile-w0 after physical preflight' >&2; exit 2 ;;
esac
mode=$1
check() {
    addr=$1 name=$2 expected=$3
    if [ "$mode" = --check-log ]; then
        read -r recorded field value extra <&3
        [ "$recorded" = "$addr" ] && [ "$field" = "$name" ] && [ -z "$extra" ] || exit 1
    else
        value=$(devmem "$addr" 32) || exit 1
    fi
    value=$(printf '%s' "$value" | tr A-F a-f)
    [ "$value" = "$expected" ] || { echo "$name $addr returned $value, expected $expected" >&2; exit 1; }
    printf '%s %s %s\n' "$addr" "$name" "$value"
}
check 0x43c40000 ID         0x4d4a5631
check 0x43c40004 BUILD      0xf6060001
check 0x43c40008 CONFIG     0xf6064001
check 0x43c4000c ABI        0x00000001
check 0x43c40014 STATUS     0x00000000
check 0x43c40018 ERROR      0x00000000
check 0x43c40048 RD_PENDING 0x00000000
check 0x43c4004c WR_PENDING 0x00000000
if [ "$mode" = --check-log ] && read -r extra <&3; then exit 1; fi
