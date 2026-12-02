#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p build/v06-w0
iverilog -g2012 -s tb_matrix_w0_extent -o build/v06-w0/extent.vvp \
    pl/rtl/control/matrix_w0_extent.sv pl/rtl/control/matrix_w0_transfer.sv \
    pl/tb/control/tb_matrix_w0_extent.sv
vvp build/v06-w0/extent.vvp
