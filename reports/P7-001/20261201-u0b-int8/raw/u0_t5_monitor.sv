module u0_t5_monitor (
    input logic clk, reset, start, done,
    input logic rx_valid, rx_ready, tx_valid, tx_ready,
    input logic [7:0] rx_keep, tx_keep,
    input logic [2:0] fill_state, compute_state,
    input logic mac_valid, mac_ready, commit_event, result_valid, result_ready,
    input logic [15:0] m_valid, n_valid
);
    bit active;
    longint cycle, previous_done, gap;
    longint window_cycles, phase_idle, phase_load, phase_overlap, phase_compute;
    longint phase_drain, phase_collect, phase_transmit;
    longint rx_fire, rx_blocked, rx_starved, tx_fire, tx_blocked, tx_starved;
    longint mac_fire, mac_blocked, mac_starved, commits, results, macs;
    longint a_bytes, b_bytes, parameter_bytes, tx_bytes;
    wire k_fire = mac_valid && mac_ready;
    wire draining = compute_state == 3'd2;
    wire collecting = compute_state == 3'd3;
    wire input_active = fill_state == 3'd1 || fill_state == 3'd2 || fill_state == 3'd3;

    always @(posedge clk) begin
        cycle = cycle + 1;
        if (reset) begin
            active = 0;
            previous_done = 0;
        end else begin
            if (start) begin
                if (active) $fatal(1, "overlapping monitored T5 starts");
                active = 1;
                gap = previous_done ? cycle - previous_done - 1 : 0;
                window_cycles = 0;
                phase_idle = 0; phase_load = 0; phase_overlap = 0; phase_compute = 0;
                phase_drain = 0; phase_collect = 0; phase_transmit = 0;
                rx_fire = 0; rx_blocked = 0; rx_starved = 0;
                tx_fire = 0; tx_blocked = 0; tx_starved = 0;
                mac_fire = 0; mac_blocked = 0; mac_starved = 0;
                commits = 0; results = 0; macs = 0;
                a_bytes = 0; b_bytes = 0; parameter_bytes = 0; tx_bytes = 0;
            end
            if (active && !start) begin
                window_cycles++;
                if (rx_valid && rx_ready) begin
                    rx_fire++;
                    case (fill_state)
                        3'd1: parameter_bytes += $countones(rx_keep);
                        3'd2: a_bytes += $countones(rx_keep);
                        3'd3: b_bytes += $countones(rx_keep);
                        default: $fatal(1, "RX outside a legal load state");
                    endcase
                end else if (rx_valid) rx_blocked++;
                else if (rx_ready) rx_starved++;
                if (tx_valid && tx_ready) begin
                    tx_fire++;
                    if (tx_keep !== 8'hff) $fatal(1, "bad fixed T5 TKEEP %h", tx_keep);
                    tx_bytes = tx_bytes + 8;
                end else if (tx_valid) tx_blocked++;
                else if (tx_ready) tx_starved++;
                if (k_fire) begin
                    mac_fire++;
                    macs += int'(m_valid) * int'(n_valid);
                end else if (mac_valid) mac_blocked++;
                else if (mac_ready) mac_starved++;
                if (commit_event) commits++;
                if (result_valid && result_ready) results++;
                if (k_fire && rx_valid && rx_ready) phase_overlap++;
                else if (k_fire) phase_compute++;
                else if (draining) phase_drain++;
                else if (collecting) phase_collect++;
                else if (tx_ready || tx_valid) phase_transmit++;
                else if (input_active) phase_load++;
                else phase_idle++;
            end
            if (done) begin
                if (!active || mac_fire != commits ||
                    window_cycles != phase_idle + phase_load + phase_overlap + phase_compute +
                    phase_drain + phase_collect + phase_transmit)
                    $fatal(1, "nonclosing U0 baseline ledger");
                $display("U0_WORK %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                    cycle, gap, window_cycles, phase_idle, phase_load, phase_overlap, phase_compute,
                    phase_drain, phase_collect, phase_transmit, rx_fire, rx_blocked, rx_starved,
                    tx_fire, tx_blocked, tx_starved, mac_fire, mac_blocked, mac_starved,
                    commits, results, macs, parameter_bytes, a_bytes, b_bytes);
                if (tx_bytes != results * 4) $fatal(1, "result/TX accounting mismatch bytes=%0d results=%0d", tx_bytes, results);
                active = 0;
                previous_done = cycle;
            end
        end
    end
endmodule

bind tb_t5_projection_m6 u0_t5_monitor u0_monitor (
    .clk(clk_compute), .reset(rst_compute), .start(dut.control.start), .done(dut.control.done_set),
    .rx_valid(s_axis_tvalid), .rx_ready(s_axis_tready), .rx_keep(s_axis_tkeep),
    .tx_valid(m_axis_tvalid), .tx_ready(m_axis_tready), .tx_keep(m_axis_tkeep),
    .fill_state(dut.projection.parallel_feed.feed.fill_state),
    .compute_state(dut.projection.compute.state),
    .mac_valid(dut.projection.mac_valid), .mac_ready(dut.projection.mac_ready),
    .commit_event(dut.projection.compute.commit_event),
    .result_valid(dut.projection.result_valid), .result_ready(dut.projection.result_ready),
    .m_valid(dut.projection.tile_req_m_valid), .n_valid(dut.projection.tile_req_n_valid)
);
