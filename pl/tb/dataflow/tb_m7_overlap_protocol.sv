`timescale 1ns/1ps
module tb_m7_overlap_protocol;
  localparam integer MAX_K = 4096;
  reg clk_compute = 0;
  always #5 clk_compute = ~clk_compute;

  reg rst_compute = 1, cancel = 0;
  reg work_valid = 0;
  wire work_ready;
  reg [31:0] work_tag = 0, work_m0 = 32'h12, work_n0 = 32'h34;
  reg [15:0] work_m_valid = 8, work_n_valid = 8, work_k_total = 0;
  reg s_axis_tvalid = 0;
  reg [63:0] s_axis_tdata = 0;
  reg [7:0] s_axis_tkeep = 8'hff;
  reg s_axis_tlast = 0;
  wire s_axis_tready;

  wire tile_req_valid;
  reg tile_req_ready = 1;
  wire [31:0] tile_req_tag, tile_req_k0, tile_req_batch, tile_req_m0, tile_req_n0, tile_req_arith_cfg;
  wire [15:0] tile_req_slice_id, tile_req_m_valid, tile_req_n_valid, tile_req_k_valid;
  wire tile_req_first_k, tile_req_last_k, tile_req_a_signed, tile_req_b_signed;
  wire [7:0] tile_req_za, tile_req_zb;
  wire mac_valid;
  reg mac_ready = 1;
  wire [31:0] mac_tag;
  wire [15:0] mac_slice_id, mac_q;
  wire [63:0] mac_a, mac_b;
  reg slice_rsp_valid = 0;
  wire slice_rsp_ready;
  reg [31:0] slice_rsp_tag = 0;
  reg [15:0] slice_rsp_slice_id = 0;
  reg slice_rsp_last_k = 0;
  wire feed_done_valid;
  reg feed_done_ready = 0;
  wire [31:0] feed_done_tag;
  wire fault, quiescent;

  m7_projection_feed_overlap #(.MAX_TOTAL_K(MAX_K)) dut (.panel_cache_cmd(2'b0), .panel_job_gen(64'b0), .panel_block_id(8'b0), .panel_shape_id(8'b0),
        .panel_job_last(1'b0), .panel_retire_ok(1'b0), .panel_invalidate(1'b0), .panel_retire_tag(32'b0), .*);

  integer errors = 0;
  integer expected_k = 0, expected_za = 0;
  integer accepted_beats = 0;
  integer exp_slice = 0, exp_q = 0;
  integer good_rsp_count = 0, tile_count = 0, mac_count = 0;
  integer overlap_beats = 0, overlap_fire = 0, bank_reuse_count = 0;
  integer current_kv = 0;
  reg score_enable = 0, response_enable = 0, manual_response_enable = 0;
  reg [31:0] manual_rsp_tag = 0;
  reg [15:0] manual_rsp_slice_id = 0;
  reg manual_rsp_last_k = 0;
  reg check_rsp_axis_fire = 0, rsp_axis_same_edge_fire = 0;
  reg expect_stop_edge = 0;
  reg saw_stalled_mac = 0, prev_mac_stall = 0;
  reg [191:0] stalled_mac_payload;

  function integer unsigned a_byte(input integer row, input integer q);
    begin a_byte = (row * 41 + q * 17 + 23) & 255; end
  endfunction
  function integer signed b_byte(input integer q, input integer col);
    integer unsigned u;
    begin u = (q * 29 + col * 31 + 7) & 255; b_byte = (u >= 128) ? (u - 256) : u; end
  endfunction
  function [63:0] expected_beat(input integer beat, input integer k_total, input integer za);
    integer s, w, lane, row, q, col;
    reg [63:0] d;
    begin
      d = 0;
      if (beat == 0) d = {56'b0, za[7:0]};
      else begin
        s = (beat - 1) / 128;
        w = (beat - 1) % 128;
        for (lane = 0; lane < 8; lane = lane + 1) begin
          if (w < 64) begin
            row = (w * 8 + lane) / 64;
            q = (w * 8 + lane) % 64;
            d[lane*8 +: 8] = a_byte(row, s*64 + q);
          end else begin
            q = w - 64;
            col = lane;
            d[lane*8 +: 8] = b_byte(s*64 + q, col);
          end
        end
      end
      expected_beat = d;
    end
  endfunction

  always @(posedge clk_compute) begin : independent_protocol_scoreboard
    reg [191:0] observed_mac;
    integer lane;
    if (rst_compute) begin
      prev_mac_stall = 0;
      if (check_rsp_axis_fire) rsp_axis_same_edge_fire = 0;
      if (score_enable) begin
        accepted_beats = 0; exp_slice = 0; exp_q = 0;
        good_rsp_count = 0; tile_count = 0; mac_count = 0;
        overlap_beats = 0; overlap_fire = 0; bank_reuse_count = 0;
        saw_stalled_mac = 0;
      end
    end else begin
      observed_mac = {mac_tag, mac_slice_id, mac_q, mac_a, mac_b};
      if (check_rsp_axis_fire && slice_rsp_valid && slice_rsp_ready && s_axis_tvalid && s_axis_tready)
        rsp_axis_same_edge_fire = 1;
      if (prev_mac_stall && !fault && !cancel && !expect_stop_edge && (!mac_valid || observed_mac !== stalled_mac_payload)) begin
        $display("FAIL MAC payload changed under backpressure"); errors = errors + 1;
      end
      if (mac_valid && !mac_ready) begin
        prev_mac_stall = 1; stalled_mac_payload = observed_mac; saw_stalled_mac = 1;
      end else prev_mac_stall = 0;

      if (score_enable && !fault && !cancel) begin
        if (s_axis_tvalid && s_axis_tready) accepted_beats = accepted_beats + 1;
        if (tile_req_valid && tile_req_ready) begin
          current_kv = (expected_k - exp_slice*64 > 64) ? 64 : expected_k - exp_slice*64;
          if (tile_req_tag !== work_tag || tile_req_slice_id !== exp_slice ||
              tile_req_first_k !== (exp_slice == 0) || tile_req_last_k !== (exp_slice*64+current_kv == expected_k) ||
              tile_req_k0 !== exp_slice*64 || tile_req_k_valid !== current_kv ||
              tile_req_m_valid !== 8 || tile_req_n_valid !== 8 || tile_req_batch !== 0 ||
              tile_req_m0 !== work_m0 || tile_req_n0 !== work_n0 || tile_req_arith_cfg !== 0 ||
              tile_req_a_signed !== 0 || tile_req_b_signed !== 1 || tile_req_za !== expected_za || tile_req_zb !== 0) begin
            $display("FAIL tile descriptor slice=%0d got id=%0d k0=%0d kv=%0d", exp_slice, tile_req_slice_id, tile_req_k0, tile_req_k_valid);
            errors = errors + 1;
          end
          if (exp_slice >= 2) bank_reuse_count = bank_reuse_count + 1;
          tile_count = tile_count + 1;
          exp_q = 0;
        end
        if (mac_valid && mac_ready) begin
          if (mac_tag !== work_tag || mac_slice_id !== exp_slice || mac_q !== exp_q) begin
            $display("FAIL MAC order expected s=%0d q=%0d got s=%0d q=%0d", exp_slice, exp_q, mac_slice_id, mac_q);
            errors = errors + 1;
          end
          for (lane = 0; lane < 8; lane = lane + 1) begin
              if (mac_a[lane*8 +: 8] !== a_byte(lane, exp_slice*64+exp_q) ||
                mac_b[lane*8 +: 8] !== (b_byte(exp_slice*64+exp_q, lane) & 255)) begin
              if (errors < 10) $display("FAIL paired vector lane=%0d s=%0d q=%0d A=%02x B=%02x", lane, exp_slice, exp_q, mac_a[lane*8 +: 8], mac_b[lane*8 +: 8]);
              errors = errors + 1;
            end
          end
          mac_count = mac_count + 1;
          exp_q = exp_q + 1;
        end
        if (slice_rsp_valid && slice_rsp_ready) begin
          if (slice_rsp_tag !== work_tag || slice_rsp_slice_id !== exp_slice ||
              slice_rsp_last_k !== ((exp_slice+1)*64 >= expected_k) || exp_q != current_kv) begin
            $display("FAIL slice response identity/order"); errors = errors + 1;
          end
          good_rsp_count = good_rsp_count + 1;
          exp_slice = exp_slice + 1;
          exp_q = 0;
        end
        if (mac_valid && mac_ready && s_axis_tvalid && s_axis_tready) overlap_fire = overlap_fire + 1;
        if (s_axis_tvalid && s_axis_tready && exp_slice < (expected_k+63)/64 && exp_slice > 0) overlap_beats = overlap_beats + 1;
        if (feed_done_valid && feed_done_ready) begin
          if (feed_done_tag !== work_tag || good_rsp_count != (expected_k+63)/64 ||
              mac_count != expected_k || tile_count != (expected_k+63)/64) begin
            $display("FAIL feed_done accounting"); errors = errors + 1;
          end
        end
      end
    end
  end

  // Independent M8 responder: derive the response from the scoreboard's
  // accepted MAC count and drive only on falling edges to avoid TB/DUT races.
  always @(negedge clk_compute) begin
    if (rst_compute || fault || cancel || (!response_enable && !manual_response_enable) || (!manual_response_enable && !score_enable)) begin
      slice_rsp_valid = 0;
    end else if (manual_response_enable) begin
      slice_rsp_tag = manual_rsp_tag;
      slice_rsp_slice_id = manual_rsp_slice_id;
      slice_rsp_last_k = manual_rsp_last_k;
      slice_rsp_valid = 1;
    end else if (exp_q == current_kv && exp_q != 0) begin
      slice_rsp_tag = work_tag;
      slice_rsp_slice_id = exp_slice;
      slice_rsp_last_k = ((exp_slice+1)*64 >= expected_k);
      slice_rsp_valid = 1;
    end else slice_rsp_valid = 0;
  end

  task automatic reset_dut;
    begin
      @(negedge clk_compute); rst_compute=1; cancel=0; work_valid=0; s_axis_tvalid=0;
      s_axis_tkeep=8'hff; s_axis_tlast=0; mac_ready=1; tile_req_ready=1;
      feed_done_ready=0; score_enable=0; response_enable=0; manual_response_enable=0; expect_stop_edge=0;
      check_rsp_axis_fire=0; rsp_axis_same_edge_fire=0;
      repeat (3) @(negedge clk_compute);
      rst_compute=0;
      repeat (2) @(negedge clk_compute);
      if (!quiescent || fault || !work_ready) begin
        $display("FAIL reset recovery state q=%b f=%b wr=%b",quiescent,fault,work_ready); errors=errors+1;
      end
    end
  endtask

  task automatic begin_work(input integer k_total, input integer za, input [31:0] tag);
    begin
      @(negedge clk_compute); work_k_total=k_total; expected_k=k_total; expected_za=za; work_tag=tag;
      accepted_beats=0; exp_slice=0; exp_q=0; good_rsp_count=0; tile_count=0; mac_count=0;
      overlap_beats=0; overlap_fire=0; bank_reuse_count=0; saw_stalled_mac=0; prev_mac_stall=0;
      work_valid=1;
      do @(posedge clk_compute); while (!work_ready);
      @(negedge clk_compute); work_valid=0; score_enable=1;
    end
  endtask

  task automatic send_beat(input integer beat, input integer k_total, input integer za,
                            input [7:0] keep, input reg last);
    begin
      @(negedge clk_compute); s_axis_tvalid=1; s_axis_tdata=expected_beat(beat,k_total,za);
      s_axis_tkeep=keep; s_axis_tlast=last;
      do @(posedge clk_compute); while (!s_axis_tready);
      @(negedge clk_compute); s_axis_tvalid=0; s_axis_tkeep=8'hff; s_axis_tlast=0;
    end
  endtask

  task automatic send_good_packet(input integer k_total, input integer za);
    integer beats, b;
    begin
      beats = 1 + ((k_total+63)/64)*128;
      for (b=0; b<beats; b=b+1) send_beat(b,k_total,za,8'hff,(b==beats-1));
    end
  endtask

  task automatic await_done_and_consume(input integer timeout_cycles);
    integer t;
    begin
      t=0;
      while (!feed_done_valid && t<timeout_cycles) begin @(negedge clk_compute); t=t+1; end
      if (!feed_done_valid) begin $display("FAIL timeout waiting feed_done"); errors=errors+1; end
      else begin
        if (feed_done_tag !== work_tag) begin $display("FAIL feed_done tag"); errors=errors+1; end
        feed_done_ready=1; @(posedge clk_compute); @(negedge clk_compute); feed_done_ready=0;
      end
    end
  endtask

  integer b;
  initial begin
    // Case A: 4 slices prove concurrent load/compute, two-bank reuse and stall recovery.
    reset_dut();
    begin_work(195, 8'h53, 32'hA001);
    mac_ready=0; response_enable=1;
    send_beat(0,195,8'h53,8'hff,0);
    for (b=1; b<=128; b=b+1) send_beat(b,195,8'h53,8'hff,0);
    wait(tile_count == 1);
    // Keep the first MAC at the queue head until the next bank has begun loading.
    for (b=0; b<12; b=b+1) send_beat(129+b,195,8'h53,8'hff,0);
    mac_ready=1;
    for (b=141; b<1+4*128; b=b+1)
      send_beat(b,195,8'h53,8'hff,(b==4*128));
    await_done_and_consume(3000);
    if (mac_count != 195 || tile_count != 4 || good_rsp_count != 4 || overlap_fire == 0 || bank_reuse_count < 2 || !saw_stalled_mac) begin
      $display("FAIL coverage A mac=%0d tile=%0d rsp=%0d overlap=%0d reuse=%0d stall=%b",mac_count,tile_count,good_rsp_count,overlap_fire,bank_reuse_count,saw_stalled_mac); errors=errors+1;
    end else $display("PASS case=overlap_4slice mac=%0d concurrent_load_mac=%0d bank_reuse=%0d stalled=%b",mac_count,overlap_fire,bank_reuse_count,saw_stalled_mac);

    // Case B: both banks are occupied (slice 0 computing/awaiting its response,
    // slice 1 fully loaded). Hold slice 2's first beat through backpressure;
    // only the matching response for slice 0 may release that bank.
    reset_dut();
    begin_work(192, 8'h35, 32'hA002);
    mac_ready=1; response_enable=0;
    for (b=0; b<=256; b=b+1) send_beat(b,192,8'h35,8'hff,0);
    wait(exp_q == 64 && slice_rsp_ready);
    if (tile_count != 1 || accepted_beats != 257 || s_axis_tready) begin
      $display("FAIL both_banks_full precondition tiles=%0d beats=%0d axis_ready=%b",tile_count,accepted_beats,s_axis_tready); errors=errors+1;
    end
    @(negedge clk_compute); s_axis_tvalid=1; s_axis_tdata=expected_beat(257,192,8'h35);
    s_axis_tkeep=8'hff; s_axis_tlast=0; check_rsp_axis_fire=1;
    repeat (4) begin
      @(posedge clk_compute);
      if (s_axis_tready || accepted_beats != 257 || !s_axis_tvalid) begin
        $display("FAIL held third-slice beat did not remain stalled beats=%0d ready=%b",accepted_beats,s_axis_tready); errors=errors+1;
      end
    end
    @(negedge clk_compute); response_enable=1;
    begin : wait_released_bank_and_accept_held_beat
      integer wait_cycles;
      wait_cycles=0;
      while (accepted_beats < 258 && wait_cycles<12) begin @(negedge clk_compute); wait_cycles=wait_cycles+1; end
      if (accepted_beats < 258) begin $display("FAIL bank not released/held beat not accepted after matching response"); errors=errors+1; end
      else begin
        s_axis_tvalid=0; s_axis_tkeep=8'hff; s_axis_tlast=0;
      end
    end
    if (accepted_beats != 258 || good_rsp_count != 1 || exp_slice != 1) begin
      $display("FAIL held beat acceptance beats=%0d responses=%0d next_compute_slice=%0d",accepted_beats,good_rsp_count,exp_slice); errors=errors+1;
    end
    if (rsp_axis_same_edge_fire) begin $display("FAIL held AXIS beat fired on response edge"); errors=errors+1; end
    check_rsp_axis_fire=0;
    for (b=258; b<385; b=b+1) send_beat(b,192,8'h35,8'hff,(b==384));
    await_done_and_consume(2000);
    if (accepted_beats != 385 || mac_count != 192 || tile_count != 3 || good_rsp_count != 3 || fault) begin
      $display("FAIL both_banks_full_completion beats=%0d mac=%0d tile=%0d rsp=%0d fault=%b",accepted_beats,mac_count,tile_count,good_rsp_count,fault); errors=errors+1;
    end else $display("PASS case=both_banks_full_response_releases_held_beat beats=%0d mac=%0d tile=%0d rsp=%0d",accepted_beats,mac_count,tile_count,good_rsp_count);

    // Case C: a wrong response fires on the same edge as a legal A word for
    // the next slice. The response error wins; neither physical RAM write
    // enable may assert and no new compute/completion may advance.
    reset_dut();
    begin_work(192, 8'h72, 32'hA003);
    mac_ready=1; response_enable=0;
    for (b=0; b<=129; b=b+1) send_beat(b,192,8'h72,8'hff,0);
    wait(slice_rsp_ready);
    @(negedge clk_compute); score_enable=0; manual_rsp_tag=work_tag^32'h1;
    manual_rsp_slice_id=0; manual_rsp_last_k=0; manual_response_enable=1;
    s_axis_tvalid=1; s_axis_tdata=expected_beat(130,192,8'h72); s_axis_tkeep=8'hff; s_axis_tlast=0;
    #1;
    if (!slice_rsp_valid || !slice_rsp_ready || !s_axis_tready ||
        !s_axis_tvalid || dut.wr_a || dut.wr_b || tile_req_valid || mac_valid || feed_done_valid) begin
      $display("FAIL malformed_response_same_edge_input preedge wr_a=%b wr_b=%b rsp=%b/%b axis=%b/%b",dut.wr_a,dut.wr_b,slice_rsp_valid,slice_rsp_ready,s_axis_tvalid,s_axis_tready); errors=errors+1;
    end
    @(posedge clk_compute);
    @(negedge clk_compute); s_axis_tvalid=0; manual_response_enable=0;
    repeat (2) @(negedge clk_compute);
    if (!fault || tile_req_valid || mac_valid || feed_done_valid || !s_axis_tready) begin
      $display("FAIL malformed_response_same_edge_input stop state"); errors=errors+1;
    end else $display("PASS case=wrong_rsp_same_edge_legal_input_no_ram_write");

    // Case D: malformed TKEEP on the next bank while current-slice MAC is stalled.
    reset_dut();
    begin_work(128, 8'h29, 32'hA002);
    mac_ready=0;
    send_beat(0,128,8'h29,8'hff,0);
    for (b=1; b<=128; b=b+1) send_beat(b,128,8'h29,8'hff,0);
    wait(tile_req_valid);
    expect_stop_edge=1;
    send_beat(129,128,8'h29,8'h7f,0);
    repeat (2) @(negedge clk_compute);
    if (!fault || tile_req_valid || mac_valid || feed_done_valid || !s_axis_tready) begin
      $display("FAIL malformed_next_tkeep terminal/ready contract"); errors=errors+1;
    end else $display("PASS case=bad_next_tkeep_while_compute");

    // Case C: premature TLAST on the last beat of next bank, while current MAC is stalled.
    reset_dut();
    begin_work(192, 8'h41, 32'hA003);
    mac_ready=0;
    send_beat(0,192,8'h41,8'hff,0);
    for (b=1; b<=128; b=b+1) send_beat(b,192,8'h41,8'hff,0);
    wait(tile_req_valid);
    for (b=129; b<256; b=b+1) send_beat(b,192,8'h41,8'hff,0);
    expect_stop_edge=1;
    send_beat(256,192,8'h41,8'hff,1);
    repeat (2) @(negedge clk_compute);
    if (!fault || tile_req_valid || mac_valid || feed_done_valid || !s_axis_tready) begin
      $display("FAIL malformed_next_tlast terminal/ready contract"); errors=errors+1;
    end else $display("PASS case=bad_next_tlast_while_compute");

    // Case D: malformed next-bank beat coincident with a ready MAC must win
    // the common same-edge error priority and must not advance the vector.
    reset_dut();
    begin_work(128, 8'h17, 32'hA004);
    mac_ready=0;
    send_beat(0,128,8'h17,8'hff,0);
    for (b=1; b<=128; b=b+1) send_beat(b,128,8'h17,8'hff,0);
    wait(mac_valid);
    @(negedge clk_compute); expect_stop_edge=1; mac_ready=1; s_axis_tvalid=1;
    s_axis_tdata=expected_beat(129,128,8'h17); s_axis_tkeep=8'h7f; s_axis_tlast=0;
    @(posedge clk_compute);
    @(negedge clk_compute); s_axis_tvalid=0; s_axis_tkeep=8'hff; mac_ready=0;
    if (!fault || mac_count != 0 || feed_done_valid || tile_req_valid) begin
      $display("FAIL same_edge_malformed_priority accepted MACs=%0d",mac_count); errors=errors+1;
    end else $display("PASS case=bad_next_tkeep_same_edge_mac_ready");

    // Case E: cancel after partially filling the alternate bank, then require reset recovery.
    reset_dut();
    begin_work(192, 8'h6c, 32'hA005);
    mac_ready=0;
    send_beat(0,192,8'h6c,8'hff,0);
    for (b=1; b<=128; b=b+1) send_beat(b,192,8'h6c,8'hff,0);
    wait(tile_req_valid);
    for (b=129; b<149; b=b+1) send_beat(b,192,8'h6c,8'hff,0);
    @(negedge clk_compute); cancel=1; s_axis_tvalid=0;
    @(negedge clk_compute); cancel=0;
    repeat (3) @(negedge clk_compute);
    if (fault || feed_done_valid || tile_req_valid || mac_valid || work_ready || !s_axis_tready) begin
      $display("FAIL cancel_partial_next state"); errors=errors+1;
    end else $display("PASS case=cancel_partial_next drop_only=1");

    // Coordination reset must discard both logical banks and accept a fresh work.
    reset_dut();
    begin_work(1, 8'h0d, 32'hA006);
    response_enable=1;
    send_good_packet(1,8'h0d);
    await_done_and_consume(1000);
    if (fault || !quiescent || mac_count != 1 || tile_count != 1 || good_rsp_count != 1) begin
      $display("FAIL reset_recovery_fresh_work"); errors=errors+1;
    end else $display("PASS case=reset_recovery_fresh_work");

    if (errors) $fatal(1,"%0d protocol scoreboard errors",errors);
    $display("PASS tb_m7_overlap_protocol");
    $finish;
  end
endmodule
