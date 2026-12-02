`timescale 1ns/1ps
`default_nettype none
module tb_u4_ab_group_feed #(parameter bit CONTINUOUS_K = 1'b0);
    import m7_u4_ab_group_pkg::*;

    localparam int TX_BEATS = 86032;
    localparam int RX_WORDS = 12288;
    logic clk_compute = 0;
    always #5 clk_compute = !clk_compute;

    logic rst_compute = 1, cancel = 0;
    logic group_valid = 0, group_ready, group_done, group_ack = 0, fault;
    logic [31:0] group_selector = 0;
    logic [63:0] group_generation = 0;
    logic [63:0] s_axis_tdata = 0;
    logic [7:0] s_axis_tkeep = 8'hff;
    logic s_axis_tvalid = 0, s_axis_tready, s_axis_tlast = 0;
    logic tile_valid, tile_ready, tile_m, tile_retire;
    logic [3:0] tile_n;
    logic [15:0] tile_k, mac_q;
    logic [7:0] tile_za;
    logic mac_valid, mac_ready;
    logic [127:0] mac_a, mac_b;
    m7_u4_ab_group_feed feeder (.*);

    logic [63:0] packets [0:TX_BEATS-1];
    logic [31:0] golden [0:RX_WORDS-1];
    typedef enum logic [1:0] {WAIT_TILE, REQUEST_SLICE, STREAM_SLICE, WAIT_RESPONSE} state_t;
    state_t state = WAIT_TILE;
    logic [15:0] slice_id = 0, saved_k = 0;
    logic saved_m = 0;
    logic [3:0] saved_n = 0;
    logic [7:0] saved_za = 0;
    logic request_ready, compute_ready, engine_fault, response_valid;
    logic result_valid, result_ready, result_last, response_last;
    logic [15:0] result_row, result_col, response_slice;
    logic [31:0] result_tag, response_tag;
    logic signed [31:0] result_value;
    logic [31:0] tag;
    logic last_slice, last_vector;
    logic [15:0] accepted, committed;
    integer drain_cycles = 0, feeder_wait = 0;
    integer cycle_count = 0, result_count = 0, tile_count = 0, vector_count = 0;
    integer stalled_vectors = 0, stalled_results = 0, tx_count = 0;
    logic mac_stalled_q = 0;
    bit inject_stalls = 1;
    logic mac_enabled;
    logic [271:0] held_mac;

    assign last_slice = CONTINUOUS_K || ({10'd0, slice_id, 6'd0} + 32'd64 == {16'd0, saved_k});
    assign last_vector = CONTINUOUS_K ? (mac_q + 16'd1 == saved_k) : (mac_q[5:0] == 6'd63);
    assign tag = 32'd1 + 32'(tile_count);
    assign tile_ready = state == WAIT_TILE && !cancel;
    assign mac_enabled = state == STREAM_SLICE && (!inject_stalls || cycle_count % 17 != 0);
    assign mac_ready = mac_enabled && compute_ready;
    assign result_ready = !inject_stalls || cycle_count % 13 != 0;
    assign tile_retire = state == WAIT_RESPONSE && response_valid && last_slice;

    compute_engine_top #(.M_ROWS(16), .N_COLS(16), .MAX_SLICE_K(CONTINUOUS_K ? 2432 : 64),
                         .MAX_TOTAL_K(2432), .DSP_MAPPING("yes"), .DSP_ROWS(12)) compute (
        .clk_compute, .rst_compute, .cancel,
        .tile_req_valid(state == REQUEST_SLICE), .tile_req_ready(request_ready),
        .tile_req_tag(tag), .tile_req_slice_id(slice_id),
        .tile_req_first_k(slice_id == 0), .tile_req_last_k(last_slice),
        .tile_req_m_valid(16'd16), .tile_req_n_valid(16'd16), .tile_req_k_valid(CONTINUOUS_K ? saved_k : 16'd64),
        .tile_req_k0({10'd0, slice_id, 6'd0}), .tile_req_batch(32'd0),
        .tile_req_m0({27'd0, saved_m, 4'd0}), .tile_req_n0({24'd0, saved_n, 4'd0}),
        .tile_req_arith_cfg(32'd0), .tile_req_a_signed(1'b0), .tile_req_b_signed(1'b1),
        .tile_req_za(saved_za), .tile_req_zb(8'd0),
        .mac_valid(mac_valid && mac_enabled),
        .mac_ready(compute_ready), .mac_tag(tag), .mac_slice_id(slice_id),
        .mac_q(CONTINUOUS_K ? mac_q : {10'd0, mac_q[5:0]}), .mac_a, .mac_b,
        .result_valid, .result_ready, .result_tag, .result_row, .result_col, .result_value, .result_last,
        .slice_rsp_valid(response_valid), .slice_rsp_ready(state == WAIT_RESPONSE),
        .slice_rsp_tag(response_tag), .slice_rsp_slice_id(response_slice), .slice_rsp_last_k(response_last),
        .fault(engine_fault), .quiescent(), .accepted_count(accepted), .committed_count(committed)
    );

    always @(posedge clk_compute) begin
        cycle_count <= cycle_count + 1;
        if (rst_compute || cancel) begin
            state <= WAIT_TILE;
            mac_stalled_q <= 0;
        end else begin
            if (!compute_ready && accepted != committed) drain_cycles <= drain_cycles + 1;
            if (mac_ready && !mac_valid) feeder_wait <= feeder_wait + 1;
            if (engine_fault) $fatal(1, "M8 fault at tile %0d", tile_count);
            if (s_axis_tvalid && s_axis_tready) tx_count <= tx_count + 1;
            if (mac_stalled_q && (!mac_valid || held_mac !== {mac_q, mac_a, mac_b}))
                $fatal(1, "operands changed while stalled at tile %0d", tile_count);
            mac_stalled_q <= mac_valid && !mac_ready;
            if (mac_valid && !mac_ready) begin
                held_mac <= {mac_q, mac_a, mac_b};
                stalled_vectors <= stalled_vectors + 1;
            end
            if (result_valid && !result_ready) stalled_results <= stalled_results + 1;
            if (result_valid && result_ready) begin
                if (result_value !== golden[result_count] || result_tag != tag ||
                    result_row != (result_count % 256) / 16 || result_col != result_count % 16 ||
                    result_last != (result_count % 256 == 255))
                    $fatal(1, "result %0d expected %h observed %h tile=%0d row=%0d col=%0d",
                           result_count, golden[result_count], result_value, tile_count, result_row, result_col);
                result_count <= result_count + 1;
            end
            case (state)
                WAIT_TILE: if (tile_valid && tile_ready) begin
                    if (tile_m != tile_count % 2 || tile_n != (tile_count % 24) / 2 ||
                        tile_k != (tile_count < 24 ? 2432 : 640))
                        $fatal(1, "unexpected N-major tile %0d", tile_count);
                    saved_m <= tile_m;
                    saved_n <= tile_n;
                    saved_k <= tile_k;
                    saved_za <= tile_za;
                    slice_id <= 0;
                    state <= REQUEST_SLICE;
                end
                REQUEST_SLICE: if (request_ready) state <= STREAM_SLICE;
                STREAM_SLICE: if (mac_valid && mac_ready) begin
                    if ((!CONTINUOUS_K && (mac_q / 64) != slice_id) || mac_q >= saved_k)
                        $fatal(1, "unexpected K index %0d in slice %0d", mac_q, slice_id);
                    vector_count <= vector_count + 1;
                    if (last_vector) state <= WAIT_RESPONSE;
                end
                WAIT_RESPONSE: if (response_valid) begin
                    if (response_tag != tag || response_slice != slice_id || response_last != last_slice)
                        $fatal(1, "slice retirement identity mismatch");
                    if (last_slice) begin
                        if (result_count != (tile_count + 1) * 256)
                            $fatal(1, "tile retired before complete output");
                        tile_count <= tile_count + 1;
                        state <= WAIT_TILE;
                    end else begin
                        slice_id <= slice_id + 1'b1;
                        state <= REQUEST_SLICE;
                    end
                end
                default: $fatal(1, "unexpected scoreboard state");
            endcase
        end
    end

    task automatic request_group(input logic [31:0] selector, input logic [63:0] generation);
        @(negedge clk_compute);
        if (!group_ready) $fatal(1, "feeder not ready for new group");
        group_selector = selector;
        group_generation = generation;
        group_valid = 1;
        @(negedge clk_compute);
        group_valid = 0;
    endtask

    task automatic send_beat(input logic [63:0] data, input logic last, input logic [7:0] keep);
        s_axis_tdata = data;
        s_axis_tlast = last;
        s_axis_tvalid = 1;
        s_axis_tkeep = keep;
        do @(posedge clk_compute); while (!s_axis_tready && !fault);
        @(negedge clk_compute);
        s_axis_tvalid = 0;
    endtask

    task automatic run_group(input int number, input int start, input int beats);
        int started, drain_start, wait_start;
        started = cycle_count;
        drain_start = drain_cycles;
        wait_start = feeder_wait;
        request_group(32'h80000020 + 32'(number), (number < 2) ? 64'd1 : 64'd2);
        for (int i = 0; i < beats; i++) begin
            send_beat(packets[start+i], i == beats - 1, 8'hff);
            if (fault) $fatal(1, "feeder rejected group %0d beat %0d", number, i);
        end
        while (!group_done && !fault) @(negedge clk_compute);
        if (fault || result_count != (number + 1)*3072 || tile_count != (number + 1)*12)
            $fatal(1, "incomplete group %0d", number);
        repeat (3) begin
            @(negedge clk_compute);
            if (!group_done || group_ready) $fatal(1, "group advanced without ACK");
        end
        group_ack = 1;
        @(negedge clk_compute);
        group_ack = 0;
        $display("PASS group=%0d TX=%0d RX=%0d cycles_including_ack=%0d",
                 number, beats*8, 12288, cycle_count-started);
        $display("V05_05_U4 group=%0d continuous=%0d seam=%0d drain=%0d mac_wait=%0d",
                 number, CONTINUOUS_K, cycle_count-started, drain_cycles-drain_start, feeder_wait-wait_start);
    endtask

    task automatic recover_stop(input bit expected_fault);
        if (fault != expected_fault || group_done || group_ready || tile_valid || mac_valid)
            $fatal(1, "stop did not contain the group");
        // Model the upstream already having two more valid beats in flight.
        repeat (2) begin
            s_axis_tvalid = 1;
            s_axis_tdata = 64'hdeadc0de01234567;
            s_axis_tkeep = 8'hff;
            s_axis_tlast = 0;
            @(posedge clk_compute);
            if (!s_axis_tready || feeder.a_wr_en || feeder.b_wr_en)
                $fatal(1, "stop did not drain/discard a pending DMA beat");
            @(negedge clk_compute);
        end
        s_axis_tvalid = 0;
        cancel = 1;
        @(negedge clk_compute);
        cancel = 0;
        @(negedge clk_compute);
        if (fault != expected_fault || group_ready)
            $fatal(1, "stop or first fault was cleared before reset");
        // The modeled transport no longer has pending valid beats.
        rst_compute = 1;
        @(negedge clk_compute);
        rst_compute = 0;
        @(negedge clk_compute);
        if (fault || !group_ready) $fatal(1, "coordinated reset did not reopen group intake");
    endtask

    initial begin
        inject_stalls = !$test$plusargs("NO_TEST_STALLS");
        $readmemh("packet.hex", packets);
        $readmemh("golden.hex", golden);
        repeat (3) @(negedge clk_compute);
        rst_compute = 0;
        // Group1 must never self-authorize. Include the golden header so a late
        // rejection and the immediate pre-header rejection have the same test boundary.
        request_group(32'h80000021, 64'd1);
        for (int i = 0; i < 4 && !fault; i++) send_beat(packets[38916+i], 0, 8'hff);
        recover_stop(1);
        request_group(32'h80000020, 64'd1);
        send_beat(packets[0], 0, 8'h7f);
        recover_stop(1);
        request_group(32'h80000020, 64'd1);
        for (int i = 0; i < 3; i++) send_beat(packets[i], 0, 8'hff);
        send_beat(64'd2, 0, 8'hff);
        recover_stop(1);
        request_group(32'h80000020, 64'd1);
        for (int i = 0; i < 4; i++) send_beat(packets[i], 0, 8'hff);
        cancel = 1;
        s_axis_tvalid = 1;
        s_axis_tdata = packets[4];
        @(posedge clk_compute);
        if (!s_axis_tready || feeder.a_wr_en || feeder.b_wr_en)
            $fatal(1, "cancel beat was not discarded on the cancel edge");
        @(negedge clk_compute);
        cancel = 0;
        recover_stop(0);
        tx_count = 0;
        run_group(0, 0, 38916);
        run_group(1, 38916, 29188);
        run_group(2, 68104, 10244);
        run_group(3, 78348, 7684);
        if (tx_count != TX_BEATS || vector_count != 73728 || result_count != RX_WORDS || tile_count != 48 ||
            (inject_stalls && (stalled_vectors == 0 || stalled_results == 0)))
            $fatal(1, "wrong replay counters");
        request_group(32'h80000023, 64'd2);
        for (int i = 0; i < 4 && !fault; i++) send_beat(packets[78348+i], 0, 8'hff);
        recover_stop(1);
        $display("PASS 48 tiles, %0d INT32, %0d MAC vectors, %0d vector stalls, %0d result stalls; bad keep, stale generation, naked/repeated group1, fault/cancel drain+reset contained",
                 result_count, vector_count, stalled_vectors, stalled_results);
        $finish;
    end
    initial begin
        #10000000;
        $fatal(1, "U4 replay timeout");
    end
endmodule

module tb_u4_ab_group_feed_continuous;
    tb_u4_ab_group_feed #(.CONTINUOUS_K(1'b1)) test();
endmodule
`default_nettype wire
