clock_path=$1
readlink() {
    test "$connection" != unbound || return 1
    printf '/sys/bus/platform/drivers/xilinx-vdma\n'
}
od() {
    case "$4" in
        */ps-clk-frequency) printf '1 252 160 85\n' ;;
        */assigned-clock-rates)
            test "$connection" != bad_dt || return 1
            printf '5 245 225 0\n' ;;
        */xlnx,sg-length-width) printf '0 0 0 17\n' ;;
        */phandle) printf '0 0 0 2\n' ;;
        */assigned-clocks|*/clocks)
            if [ "$connection" = wrong_index ]; then printf '0 0 0 2 0 0 0 16\n';
            else printf '0 0 0 2 0 0 0 15\n'; fi ;;
        *) return 2 ;;
    esac
}
devmem() {
    case "$1" in
        0xF8000170) printf '%s\n' "$ctrl" ;;
        0xF8000178) printf '%s\n' "$gate" ;;
        0xF800010C) printf '%s\n' "$status" ;;
        0xF8000108) printf '%s\n' "$pll_reg" ;;
        *) return 2 ;;
    esac
}
case_run() (
    name=$1 expected=$2 ctrl=$3 gate=$4 status=$5 pll_reg=$6 connection=$7
    if (set --; . "$clock_path"); then result=0; else result=$?; fi
    printf '%s exit=%s expected=%s\n' "$name" "$result" "$expected"
    test "$result" = "$expected"
)
set -e
case_run rounded100 0 0x00101200 0x0 0x3f 0x36000 bound
case_run fifty 1 0x00600600 0x0 0x3f 0x36000 bound
case_run unlocked 1 0x00101200 0x0 0x0 0x36000 bound
case_run bypassed 1 0x00101200 0x0 0x3f 0x36010 bound
case_run reset 1 0x00101200 0x0 0x3f 0x36001 bound
case_run gated 1 0x00101200 0x1 0x3f 0x36000 bound
case_run zero_divider 1 0x00100000 0x0 0x3f 0x36000 bound
case_run unbound 1 0x00101200 0x0 0x3f 0x36000 unbound
case_run missing_dt 1 0x00101200 0x0 0x3f 0x36000 bad_dt
case_run blank_register 1 0x00101200 "" 0x3f 0x36000 bound

case_run wrong_index 1 0x00101200 0x0 0x3f 0x36000 wrong_index
