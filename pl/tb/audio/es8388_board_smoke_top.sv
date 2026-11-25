module es8388_board_smoke_top (
    input wire sys_clk,
    input wire aud_bclk,
    input wire aud_lrc,
    input wire aud_adcdat,
    output wire aud_mclk,
    inout wire aud_scl,
    inout wire aud_sda
);
    wire mclk_locked;
    (* keep = "true" *) wire adc_bclk_pad;
    wire adc_bclk;
    (* keep = "true" *) wire smoke_start;
    (* keep = "true" *) wire smoke_done;
    (* keep = "true" *) wire smoke_pass;
    (* keep = "true" *) wire [31:0] smoke_signature;
    (* keep = "true" *) wire [31:0] smoke_sample_count;
    (* keep = "true" *) wire [31:0] smoke_first_sample;
    (* keep = "true" *) wire [31:0] smoke_last_sample;
    (* keep = "true" *) wire [31:0] smoke_diagnostics;
    (* ASYNC_REG = "TRUE" *) reg [1:0] lock_sync = 0;

    es8388_smoke_clock master_clock (
        .clk_in1(sys_clk),
        .clk_out1(aud_mclk),
        .reset(1'b0),
        .locked(mclk_locked)
    );

    always @(posedge sys_clk) lock_sync <= {lock_sync[0], mclk_locked};
    IBUF adc_clock_pad (.I(aud_bclk), .O(adc_bclk_pad));
    BUFG adc_clock_buffer (.I(adc_bclk_pad), .O(adc_bclk));

    es8388_board_smoke test_core (
        .clk(sys_clk), .start(smoke_start && lock_sync[1]),
        .aud_bclk(adc_bclk), .aud_lrc(aud_lrc), .aud_adcdat(aud_adcdat),
        .aud_scl(aud_scl), .aud_sda(aud_sda),
        .done(smoke_done), .pass(smoke_pass), .signature(smoke_signature),
        .sample_count(smoke_sample_count), .first_sample(smoke_first_sample),
        .last_sample(smoke_last_sample), .diagnostics(smoke_diagnostics)
    );

    es8388_smoke_vio vio (
        .clk(sys_clk),
        .probe_out0(smoke_start),
        .probe_in0(smoke_done), .probe_in1(smoke_pass), .probe_in2(smoke_signature),
        .probe_in3(smoke_sample_count), .probe_in4(smoke_first_sample),
        .probe_in5(smoke_last_sample), .probe_in6(smoke_diagnostics)
    );
endmodule
