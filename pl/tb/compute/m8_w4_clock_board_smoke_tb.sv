`timescale 1ns/1ps
`default_nettype none

module m8_w4_clock_board_smoke_tb #(
    parameter bit W4_EXTRA_PIPELINE = 1'b0,
    parameter bit W4_TILE_PIPELINE = 1'b0
);
    reg clk = 1'b0;
    reg start = 1'b0;
    wire done, pass;
    wire [31:0] signature;
    integer cycles;
    always #5 clk = ~clk;

    m8_w4_clock_board_smoke #(
        .W4_EXTRA_PIPELINE(W4_EXTRA_PIPELINE), .W4_TILE_PIPELINE(W4_TILE_PIPELINE)
    ) dut (
        .clk_compute(clk), .start(start), .done(done), .pass(pass), .signature(signature)
    );

    initial begin
        repeat (5) @(posedge clk);
        start <= 1'b1;
        cycles = 0;
        while (!done && cycles < 3000) begin
            @(posedge clk);
            cycles = cycles + 1;
        end
        if (!done) $fatal(1, "timeout cycles=%0d", cycles);
        if (!pass || signature !== 32'h4d385734)
            $fatal(1, "FAIL signature=%08x cycles=%0d", signature, cycles);
        $display("PASS M8_W4_CLOCK_BOARD_SMOKE results=512 slices=2 cycles=%0d signature=%08x", cycles, signature);
        $finish;
    end
endmodule

`default_nettype wire
