`default_nettype none

module m8_w4_clock_board_smoke_top #(
    parameter integer COMPUTE_MHZ = 100,
    parameter bit W4_EXTRA_PIPELINE = 1'b0,
    parameter bit W4_TILE_PIPELINE = 1'b0
) (
    input wire sys_clk
);
    localparam real CLKFB_MULT = (COMPUTE_MHZ == 100) ? 12.0 :
                                 ((COMPUTE_MHZ == 125 || COMPUTE_MHZ == 150) ? 15.0 :
                                  ((COMPUTE_MHZ == 160) ? 16.0 : COMPUTE_MHZ / 10.0));
    localparam real CLKOUT_DIV = (COMPUTE_MHZ == 100 || COMPUTE_MHZ == 125) ? 6.0 : 5.0;
    wire mmcm_clk, mmcm_fb, mmcm_fb_buf, clk_compute, mmcm_locked;
    (* ASYNC_REG = "TRUE" *) reg [1:0] locked_sync;

    (* keep = "true" *) wire smoke_start;
    (* keep = "true" *) wire smoke_done;
    (* keep = "true" *) wire smoke_pass;
    (* keep = "true" *) wire [31:0] smoke_signature;

    MMCME2_BASE #(
        .BANDWIDTH("OPTIMIZED"), .CLKFBOUT_MULT_F(CLKFB_MULT),
        .CLKFBOUT_PHASE(0.0), .CLKIN1_PERIOD(20.000),
        .DIVCLK_DIVIDE(1), .CLKOUT0_DIVIDE_F(CLKOUT_DIV),
        .CLKOUT0_PHASE(0.0), .CLKOUT0_DUTY_CYCLE(0.5), .STARTUP_WAIT("FALSE")
    ) compute_mmcm (
        .CLKIN1(sys_clk), .CLKFBIN(mmcm_fb_buf), .RST(1'b0), .PWRDWN(1'b0),
        .CLKFBOUT(mmcm_fb), .CLKOUT0(mmcm_clk), .LOCKED(mmcm_locked)
    );
    BUFG feedback_buf (.I(mmcm_fb), .O(mmcm_fb_buf));
    BUFG compute_buf (.I(mmcm_clk), .O(clk_compute));

    always @(posedge clk_compute or negedge mmcm_locked) begin
        if (!mmcm_locked) locked_sync <= 2'b00;
        else locked_sync <= {locked_sync[0], 1'b1};
    end

    m8_w4_clock_board_smoke #(
        .W4_EXTRA_PIPELINE(W4_EXTRA_PIPELINE), .W4_TILE_PIPELINE(W4_TILE_PIPELINE)
    ) test_core (
        .clk_compute(clk_compute), .start(smoke_start && locked_sync[1]),
        .done(smoke_done), .pass(smoke_pass), .signature(smoke_signature)
    );

    m8_w4_clock_smoke_vio vio (
        .clk(clk_compute), .probe_out0(smoke_start),
        .probe_in0(smoke_done), .probe_in1(smoke_pass), .probe_in2(smoke_signature)
    );
endmodule

`default_nettype wire
