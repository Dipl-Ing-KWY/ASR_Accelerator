`timescale 1ns/1ps
`default_nettype none
module tb_t5_panel_cache_edges;
    localparam logic [63:0] GEN = 64'h1122_3344_0000_0001;
    localparam logic [7:0] ZA = 8'h2a;
    localparam logic [31:0] FILL_TAG = 32'h5100_0001;
    localparam logic [31:0] HIT_TAG = 32'h5100_0002;
    localparam logic [31:0] BAD_HIT_TAG = 32'h5100_0003;
    localparam logic [31:0] COLD_TAG = 32'h5100_0004;

    logic clk=0, rst=1, cancel=0;
    always #5 clk=~clk;
    logic work_valid=0;
    wire work_ready;
    logic [31:0] work_tag=0, work_m0=0, work_n0=0;
    logic [15:0] work_m_valid=16, work_n_valid=16, work_k_total=640;
    logic [1:0] panel_cache_cmd=0;
    logic [63:0] panel_job_gen=GEN;
    logic [7:0] panel_block_id=2, panel_shape_id=1;
    logic panel_job_last=0, panel_retire_ok=0;
    logic [31:0] panel_retire_tag=0;
    logic panel_invalidate=0;
    logic s_axis_tvalid=0;
    logic [63:0] s_axis_tdata=0;
    logic [7:0] s_axis_tkeep=8'hff;
    logic s_axis_tlast=0;
    wire s_axis_tready;
    wire tile_req_valid;
    wire [31:0] tile_req_tag;
    wire [15:0] tile_req_slice_id;
    wire tile_req_first_k, tile_req_last_k;
    wire [15:0] tile_req_m_valid, tile_req_n_valid, tile_req_k_valid;
    wire [31:0] tile_req_k0, tile_req_batch, tile_req_m0, tile_req_n0, tile_req_arith_cfg;
    wire tile_req_a_signed, tile_req_b_signed;
    wire [7:0] tile_req_za, tile_req_zb;
    logic tile_req_ready=1;
    wire mac_valid;
    logic mac_ready=1;
    wire [31:0] mac_tag;
    wire [15:0] mac_slice_id, mac_q;
    wire [127:0] mac_a, mac_b;
    wire slice_rsp_ready;
    wire feed_done_valid;
    logic feed_done_ready=1;
    wire [31:0] feed_done_tag;
    wire fault, quiescent;

    wire slice_rsp_valid;
    wire [31:0] slice_rsp_tag;
    wire [15:0] slice_rsp_slice_id;
    wire slice_rsp_last_k;
    assign slice_rsp_valid = dut.compute_state == 3'd3;
    assign slice_rsp_tag = dut.tag_q;
    assign slice_rsp_slice_id = dut.compute_slice_q;
    assign slice_rsp_last_k = dut.compute_last_q;

    m7_projection_feed_overlap #(.MAX_TOTAL_K(2432), .M_ROWS(16), .N_COLS(16), .T5_PANEL_CACHE(1'b1)) dut (
        .clk_compute(clk), .rst_compute(rst), .cancel(cancel),
        .work_valid(work_valid), .work_ready(work_ready), .work_tag(work_tag),
        .work_m0(work_m0), .work_n0(work_n0), .work_m_valid(work_m_valid),
        .work_n_valid(work_n_valid), .work_k_total(work_k_total),
        .panel_cache_cmd(panel_cache_cmd), .panel_job_gen(panel_job_gen),
        .panel_block_id(panel_block_id), .panel_shape_id(panel_shape_id),
        .panel_job_last(panel_job_last), .panel_retire_ok(panel_retire_ok),
        .panel_retire_tag(panel_retire_tag), .panel_invalidate(panel_invalidate),
        .s_axis_tvalid(s_axis_tvalid), .s_axis_tdata(s_axis_tdata),
        .s_axis_tkeep(s_axis_tkeep), .s_axis_tlast(s_axis_tlast), .s_axis_tready(s_axis_tready),
        .tile_req_valid(tile_req_valid), .tile_req_ready(tile_req_ready),
        .tile_req_tag(tile_req_tag), .tile_req_slice_id(tile_req_slice_id),
        .tile_req_first_k(tile_req_first_k), .tile_req_last_k(tile_req_last_k),
        .tile_req_m_valid(tile_req_m_valid), .tile_req_n_valid(tile_req_n_valid),
        .tile_req_k_valid(tile_req_k_valid), .tile_req_k0(tile_req_k0),
        .tile_req_batch(tile_req_batch), .tile_req_m0(tile_req_m0), .tile_req_n0(tile_req_n0),
        .tile_req_arith_cfg(tile_req_arith_cfg), .tile_req_a_signed(tile_req_a_signed),
        .tile_req_b_signed(tile_req_b_signed), .tile_req_za(tile_req_za), .tile_req_zb(tile_req_zb),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_tag(mac_tag),
        .mac_slice_id(mac_slice_id), .mac_q(mac_q), .mac_a(mac_a), .mac_b(mac_b),
        .slice_rsp_valid(slice_rsp_valid), .slice_rsp_tag(slice_rsp_tag),
        .slice_rsp_slice_id(slice_rsp_slice_id), .slice_rsp_last_k(slice_rsp_last_k),
        .slice_rsp_ready(slice_rsp_ready), .feed_done_valid(feed_done_valid),
        .feed_done_tag(feed_done_tag), .feed_done_ready(feed_done_ready), .fault(fault),
        .quiescent(quiescent)
    );

    integer lane_checks=0;
    integer active_check=0;
    integer expected_n0=0;
    integer expected_tag=0;
    integer expected_q=0;
    integer beat_count=0;
    integer axis_count=0;
    integer mac_count=0;
    integer total_mac_vectors=0;
    integer timeout=0;

    function automatic [7:0] a_ref(input integer row, input integer k);
        a_ref = (row*29 + k*7 + 8'h31) & 8'hff;
    endfunction
    function automatic [7:0] b_ref(input integer k, input integer col);
        b_ref = (k*11 + col*13 + 8'h55) & 8'hff;
    endfunction
    function automatic [63:0] pack_a(input integer slice_id, input integer beat_id);
        integer row_id, word_id, lane_id, kk;
        reg [63:0] value;
        begin
            row_id=beat_id/8; word_id=beat_id%8; value=0;
            for (lane_id=0; lane_id<8; lane_id=lane_id+1) begin
                kk=slice_id*64+word_id*8+lane_id;
                value[lane_id*8 +: 8]=a_ref(row_id,kk);
            end
            pack_a=value;
        end
    endfunction
    function automatic [63:0] pack_b(input integer slice_id, input integer beat_id);
        integer k_id, group_id, lane_id, kk, col;
        reg [63:0] value;
        begin
            k_id=beat_id/2; group_id=beat_id%2; value=0;
            for (lane_id=0; lane_id<8; lane_id=lane_id+1) begin
                kk=slice_id*64+k_id; col=group_id*8+lane_id;
                value[lane_id*8 +: 8]=b_ref(kk,col);
            end
            pack_b=value;
        end
    endfunction

    always @(posedge clk) begin
        if (!rst && active_check && mac_valid && mac_ready) begin
            expected_q=mac_slice_id*64+mac_q;
            if (mac_tag !== expected_tag || expected_q !== mac_count)
                $fatal(1,"MAC tag/order mismatch tag=%h expected_tag=%h slice=%0d q=%0d absolute_q=%0d expected_q=%0d",mac_tag,expected_tag,mac_slice_id,mac_q,expected_q,mac_count);
            for (integer r=0; r<16; r=r+1)
                if (mac_a[r*8 +: 8] !== a_ref(r,expected_q))
                    $fatal(1,"A lane mismatch n0=%0d slice=%0d q=%0d row=%0d got=%h expected=%h",expected_n0,mac_slice_id,mac_q,r,mac_a[r*8 +:8],a_ref(r,expected_q));
            for (integer c=0; c<16; c=c+1)
                if (mac_b[c*8 +: 8] !== b_ref(expected_q,c))
                    $fatal(1,"B lane mismatch n0=%0d slice=%0d q=%0d col=%0d got=%h expected=%h",expected_n0,mac_slice_id,mac_q,c,mac_b[c*8 +:8],b_ref(expected_q,c));
            lane_checks=lane_checks+32;
            mac_count=mac_count+1;
            total_mac_vectors=total_mac_vectors+1;
        end
        if (!rst && active_check && tile_req_valid && tile_req_ready) begin
            if (tile_req_tag !== expected_tag || tile_req_n0 !== expected_n0 ||
                tile_req_k0 !== tile_req_slice_id*64 || tile_req_k_valid !== 64 ||
                tile_req_first_k !== (tile_req_slice_id==0) || tile_req_last_k !== (tile_req_slice_id==9) ||
                tile_req_za !== ZA || tile_req_a_signed !== 0 || tile_req_b_signed !== 1 || tile_req_zb !== 0)
                $fatal(1,"tile descriptor mismatch n0=%0d slice=%0d",expected_n0,tile_req_slice_id);
        end
    end

    task automatic reset_dut;
        begin
            @(negedge clk); rst=1; work_valid=0; s_axis_tvalid=0;
            panel_retire_ok=0; panel_invalidate=0; active_check=0;
            repeat(3) @(negedge clk); rst=0; repeat(3) @(negedge clk);
            if (!work_ready || dut.panel_committed_valid_q) $fatal(1,"reset did not clear cache/owner");
        end
    endtask
    task automatic start_work(input logic [31:0] tag, input logic [1:0] cmd, input integer n0, input logic [7:0] za);
        begin
            @(negedge clk);
            if (!work_ready) $fatal(1,"work not ready at start tag=%h",tag);
            work_tag=tag; work_n0=n0; panel_cache_cmd=cmd;
            work_valid=1;
            @(posedge clk);
            if (!(work_valid && work_ready)) $fatal(1,"work request not accepted tag=%h",tag);
            @(negedge clk); work_valid=0;
            expected_tag=tag; expected_n0=n0; active_check=1; mac_count=0;
            send_axis({56'b0,za},1'b0);
        end
    endtask
    task automatic send_axis(input logic [63:0] data, input logic last);
        begin
            @(negedge clk); s_axis_tvalid=1; s_axis_tdata=data; s_axis_tkeep=8'hff; s_axis_tlast=last;
            do @(posedge clk); while (!(s_axis_tvalid && s_axis_tready));
            axis_count=axis_count+1;
            @(negedge clk); s_axis_tvalid=0; s_axis_tlast=0;
        end
    endtask
    task automatic send_packet(input logic fill_a);
        integer s,t;
        begin
            for (s=0; s<10; s=s+1) begin
                if (fill_a) for (t=0; t<128; t=t+1) send_axis(pack_a(s,t),1'b0);
                for (t=0; t<128; t=t+1) send_axis(pack_b(s,t),(s==9 && t==127));
            end
        end
    endtask
    task automatic wait_done;
        begin
            timeout=0;
            while (!feed_done_valid && timeout<100000) begin @(negedge clk); timeout=timeout+1; end
            if (timeout>=100000) $fatal(1,"timed out waiting for feed_done");
            if (feed_done_tag !== expected_tag || mac_count!=640)
                $fatal(1,"completion mismatch tag=%h macs=%0d",feed_done_tag,mac_count);
            @(negedge clk);
            active_check=0;
        end
    endtask
    task automatic retire(input logic [31:0] tag);
        begin
            @(negedge clk); panel_retire_tag=tag; panel_retire_ok=1;
            @(negedge clk); panel_retire_ok=0;
        end
    endtask
    task automatic expect_cold_hit_reject(input logic [31:0] tag);
        integer before_axis;
        begin
            before_axis=axis_count;
            @(negedge clk); work_tag=tag; work_n0=16; panel_cache_cmd=2'b10; work_valid=1;
            @(posedge clk);
            if (!(work_valid && work_ready)) $fatal(1,"cold HIT request was not sampled");
            @(negedge clk); work_valid=0;
            repeat(2) @(negedge clk);
            if (!fault || axis_count!=before_axis || dut.panel_committed_valid_q || tile_req_valid || mac_valid || dut.reader_rd_en)
                $fatal(1,"cold HIT was not rejected before AXIS/data side effects");
            $display("PASS EDGE cold_hit_reject tag=%h axis_delta=%0d",tag,axis_count-before_axis);
        end
    endtask

    initial begin
        repeat(3) @(negedge clk); rst=0; repeat(3) @(negedge clk);
        if (work_ready !== 1'b1) $fatal(1,"initial feeder not ready");

        expect_cold_hit_reject(COLD_TAG);
        reset_dut();

        // Fill is held pending after response consumption until matching M6 retirement.
        start_work(FILL_TAG,2'b01,0,ZA);
        send_packet(1'b1);
        wait_done();
        if (!dut.panel_owner_wait_retire_q || dut.panel_committed_valid_q || work_ready)
            $fatal(1,"FILL published or accepted another work before retirement");
        retire(FILL_TAG ^ 32'h8000_0000);
        if (!dut.panel_owner_wait_retire_q || dut.panel_committed_valid_q || work_ready)
            $fatal(1,"wrong-tag retirement released pending FILL");
        $display("PASS EDGE wrong_tag_retire_keeps_pending");
        panel_invalidate=1; @(negedge clk); panel_invalidate=0; #1;
        if (!work_ready || dut.panel_committed_valid_q || dut.panel_owner_valid_q)
            $fatal(1,"ABORT-like idle invalidation did not clear pending ownership ready=%b committed=%b owner=%b wait=%b fill=%0d compute=%0d fault=%b",work_ready,dut.panel_committed_valid_q,dut.panel_owner_valid_q,dut.panel_owner_wait_retire_q,dut.fill_state,dut.compute_state,fault);
        expect_cold_hit_reject(32'h5100_0005);
        reset_dut();

        start_work(FILL_TAG,2'b01,0,ZA);
        send_packet(1'b1);
        wait_done();
        if (dut.panel_committed_valid_q) $fatal(1,"FILL committed before retire");
        retire(FILL_TAG);
        if (!dut.panel_committed_valid_q || !work_ready) $fatal(1,"matching retirement did not publish FILL");
        $display("PASS EDGE fill_publish_on_matching_retire");

        start_work(HIT_TAG,2'b10,16,ZA);
        send_packet(1'b0);
        wait_done();
        if (!dut.panel_committed_valid_q || dut.panel_committed_gen_q !== GEN || dut.panel_committed_za_q !== ZA)
            $fatal(1,"successful HIT changed committed panel identity");
        retire(HIT_TAG);
        $display("PASS EDGE actual_fill_and_hit_lanes q=0..639 row=0..15 col=0..15 lane_checks=%0d",lane_checks);

        // A real reset while a key is committed must force the next HIT cold.
        reset_dut();
        expect_cold_hit_reject(32'h5100_0007);
        reset_dut();
        start_work(FILL_TAG,2'b01,0,ZA);
        send_packet(1'b1);
        wait_done();
        retire(FILL_TAG);

        axis_count=0;
        start_work(BAD_HIT_TAG,2'b10,32,ZA^8'h01);
        repeat(3) @(negedge clk);
        if (!fault || axis_count!=1 || dut.fill_state!=3'd5 || dut.reader_rd_en ||
            tile_req_valid || mac_valid || dut.wr_a || dut.wr_b)
            $fatal(1,"wrong-Za HIT did not stop after PARAM only axis=%0d",axis_count);
        $display("PASS EDGE wrong_za_param_only axis=%0d reads=0 writes=0 tiles=0",axis_count);
        reset_dut();
        expect_cold_hit_reject(32'h5100_0006);
        $display("PASS T5_PANEL_CACHE_EDGES mac_vectors=%0d lane_checks=%0d",total_mac_vectors,lane_checks);
        $finish;
    end

    initial begin
        repeat (500000) @(posedge clk);
        $fatal(1,"T5 panel cache edge watchdog");
    end
endmodule
`default_nettype wire
