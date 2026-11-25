module audio_board_smoke_top (
    input wire sys_clk
);
    (* keep = "true" *) wire smoke_start;
    (* keep = "true" *) wire smoke_done;
    (* keep = "true" *) wire smoke_pass;
    (* keep = "true" *) wire [31:0] smoke_signature;

    (* keep_hierarchy = "yes" *) audio_board_smoke test_core (
        .clk(sys_clk),
        .start(smoke_start),
        .done(smoke_done),
        .pass(smoke_pass),
        .signature(smoke_signature)
    );

    audio_smoke_vio vio (
        .clk(sys_clk),
        .probe_out0(smoke_start),
        .probe_in0(smoke_done),
        .probe_in1(smoke_pass),
        .probe_in2(smoke_signature)
    );
endmodule
