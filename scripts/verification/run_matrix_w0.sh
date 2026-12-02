#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p build/v06-w0
iverilog -g2012 -s tb_matrix_w0_transfer -o build/v06-w0/transfer.vvp \
    pl/rtl/control/matrix_w0_transfer.sv pl/tb/control/tb_matrix_w0_transfer.sv
vvp build/v06-w0/transfer.vvp
