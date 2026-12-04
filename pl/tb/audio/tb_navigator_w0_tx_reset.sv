`timescale 1ns/1ps
`default_nettype none

module tb_navigator_w0_tx_reset;
    reg axi_clk = 0;
    reg bclk_raw = 0;
    reg bclk_enable = 1;
    wire bclk = bclk_enable && bclk_raw;
    always #5 axi_clk = ~axi_clk;
    always #8 bclk_raw = ~bclk_raw;

    // Independent stage-level checks with the local clock held low.
    reg probe_clk = 0;
    reg probe_request = 1;
    wire probe_reset;
    navigator_w0_tx_reset probe_stage(probe_clk, probe_request, probe_reset);

    reg audio_rst = 1;
    reg mclk_locked = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] lock_sync = 0;
    always @(posedge axi_clk or posedge audio_rst)
        if (audio_rst) lock_sync <= 0;
        else lock_sync <= {lock_sync[0], mclk_locked};

    wire tx_reset;
    navigator_w0_tx_reset integrated_stage(
        .clk(axi_clk), .reset_request(audio_rst || !lock_sync[1]), .reset_out(tx_reset)
    );

    reg [31:0] control = 0;
    reg lrck = 1;
    integer lrck_edges = 0;
    wire [31:0] status;
    reg codec_ready = 1;
    reg codec_busy = 0;
    reg codec_fault = 0;
    reg dac_unmuted = 0;
    wire dac_play, dac_data, axis_ready;
    reg [31:0] axis_data = 0;
    reg [3:0] axis_keep = 4'hf;
    reg axis_valid = 0;
    reg axis_last = 0;
    integer epoch_accepts = 0;
    integer total_accepts = 0;
    integer serialized_new = 0;
    reg new_epoch = 0;
    reg previous_stall = 0;
    reg [31:0] previous_data;
    reg [3:0] previous_keep;
    reg previous_last;

    navigator_audio_tx tx (
        .axi_clk(axi_clk), .axi_reset(tx_reset), .bclk(bclk), .lrck(lrck),
        .control(control), .status(status), .codec_ready(codec_ready),
        .codec_busy(codec_busy), .codec_fault(codec_fault), .dac_unmuted(dac_unmuted),
        .dac_play(dac_play), .dac_data(dac_data), .axis_data(axis_data),
        .axis_keep(axis_keep), .axis_valid(axis_valid), .axis_last(axis_last),
        .axis_ready(axis_ready)
    );

    always @(posedge bclk or posedge tx_reset) begin
        if (tx_reset) begin
            lrck <= 1;
            lrck_edges <= 0;
        end else if (lrck_edges == 31) begin
            lrck <= ~lrck;
            lrck_edges <= 0;
        end else begin
            lrck_edges <= lrck_edges + 1;
        end
    end

    // Observe the actual TX FIFO-to-serializer handoff, not just AXIS input
    // acceptance, so stale/duplicated payload after reset is detectable.
    always @(posedge bclk) begin
        if (!tx_reset && new_epoch && tx.serializer.frame_ready && tx.serializer.frame_valid) begin
            if (serialized_new >= 4 ||
                tx.serializer.frame_data !== (32'h62000000 + serialized_new) ||
                tx.serializer.frame_last !== (serialized_new == 3))
                $fatal(1, "stale/duplicate serialized word ordinal=%0d data=%08x last=%b",
                       serialized_new, tx.serializer.frame_data, tx.serializer.frame_last);
            serialized_new = serialized_new + 1;
        end
    end

    always @(posedge axi_clk) begin
        if (axis_valid && axis_ready && !tx_reset) begin
            if (!new_epoch) begin
                if (epoch_accepts >= 257 || axis_data !== (32'h51000000 + epoch_accepts) || axis_last)
                    $fatal(1, "unexpected/duplicate old-epoch beat ordinal=%0d data=%08x last=%b",
                           epoch_accepts, axis_data, axis_last);
            end else if (epoch_accepts >= 4 ||
                         axis_data !== (32'h62000000 + epoch_accepts) ||
                         axis_last !== (epoch_accepts == 3)) begin
                $fatal(1, "unexpected new-epoch beat ordinal=%0d data=%08x last=%b",
                       epoch_accepts, axis_data, axis_last);
            end
            epoch_accepts = epoch_accepts + 1;
            total_accepts = total_accepts + 1;
        end
    end

    // Source-side AXIS contract: once stalled, source data/keep/last and
    // VALID remain fixed until transfer or reset of the complete epoch.
    always @(negedge axi_clk) begin
        if (previous_stall && !tx_reset &&
            (!axis_valid || axis_data !== previous_data ||
             axis_keep !== previous_keep || axis_last !== previous_last))
            $fatal(1, "AXIS source changed a stalled beat");
        previous_stall = axis_valid && !axis_ready && !tx_reset;
        if (previous_stall) begin
            previous_data = axis_data;
            previous_keep = axis_keep;
            previous_last = axis_last;
        end
    end

    task automatic send_frame(input [31:0] data, input bit last);
        integer waits;
        begin
            @(negedge axi_clk);
            axis_data = data;
            axis_keep = 4'hf;
            axis_last = last;
            axis_valid = 1;
            waits = 0;
            while (!axis_ready && !tx_reset && waits < 2000) begin
                @(negedge axi_clk);
                waits = waits + 1;
            end
            if (!axis_ready || tx_reset) $fatal(1, "AXIS frame not accepted before reset/timeout");
            @(posedge axi_clk);
            #1;
            @(negedge axi_clk);
            axis_valid = 0;
        end
    endtask

    initial begin : run_test
        integer i;
        // Reset output starts asserted. Deasserting request with the clock
        // stopped must not release; one rising local edge releases it.
        #1;
        if (!probe_reset) $fatal(1, "probe stage did not initialize asserted");
        probe_request = 0;
        #2;
        if (!probe_reset) $fatal(1, "reset release was not clocked");
        probe_clk = 1;
        #1;
        if (probe_reset) $fatal(1, "reset did not release on local clock edge");
        probe_clk = 0;
        probe_request = 1;
        #1;
        if (!probe_reset) $fatal(1, "assertion was not asynchronous while local clock stopped");
        probe_request = 0;
        #2;
        if (!probe_reset) $fatal(1, "reset released without a local clock edge");
        probe_clk = 1;
        #1;
        if (probe_reset) $fatal(1, "reacquired reset did not release on local edge");

        // Release source reset, qualify lock through the same two-stage chain,
        // then allow the integrated local reset stage one additional edge.
        repeat (3) @(negedge axi_clk);
        audio_rst = 0;
        mclk_locked = 1;
        wait (lock_sync[1]);
        #1;
        if (!tx_reset) $fatal(1, "integrated reset skipped the post-lock release edge");
        @(posedge axi_clk);
        #1;
        if (tx_reset) $fatal(1, "integrated reset did not release after qualified lock");

        // Fill the playback FIFO while muted, then present one extra beat and
        // lose lock during its backpressure. The PS-owned producer reset is
        // independent: keep its VALID/payload stable throughout lock loss.
        control = 32'h80000000 | 24'd300;
        wait (status[27]);
        repeat (3) @(negedge axi_clk);
        for (i = 0; i < 257; i = i + 1)
            send_frame(32'h51000000 + i, 1'b0);
        if (epoch_accepts != 257 || axis_ready)
            $fatal(1, "expected full playback FIFO after 257 handshakes: accepts=%0d ready=%b",
                   epoch_accepts, axis_ready);
        @(negedge axi_clk);
        axis_valid = 1;
        axis_data = 32'h51ffffff;
        axis_keep = 4'hf;
        axis_last = 0;
        if (axis_ready) $fatal(1, "expected held source beat to stall");
        bclk_enable = 0;
        mclk_locked = 0;
        wait (!lock_sync[1]);
        #1;
        if (!tx_reset) $fatal(1, "lock loss did not asynchronously assert integrated reset");
        if (axis_ready || !axis_valid || axis_data !== 32'h51ffffff || axis_last)
            $fatal(1, "reset failed to gate a stalled input beat immediately");
        // The established TX datapath clears its registered control state on
        // the first local edge; the asynchronous assertion already blocks
        // FIFO writes/reads and the serializer reset path.
        @(posedge axi_clk);
        #1;
        if (dac_play || status[23:0] != 0)
            $fatal(1, "reset did not gate stale playback state: %08x", status);
        if (epoch_accepts != 257)
            $fatal(1, "stalled beat was incorrectly counted during reset");
        if (!axis_valid || axis_data !== 32'h51ffffff || axis_keep !== 4'hf || axis_last)
            $fatal(1, "lock loss incorrectly canceled the PS-owned source beat");

        // Only explicit PS audio reset cancels the independent DMA/source
        // packet. Keep the candidate reset asserted while the producer drops
        // VALID and the software disarms, then reacquire lock for a fresh job.
        @(negedge axi_clk);
        audio_rst = 1;
        #1;
        if (!tx_reset) $fatal(1, "explicit producer reset did not assert TX reset");
        axis_valid = 0;
        control = 0;
        repeat (2) @(negedge axi_clk);
        audio_rst = 0;
        epoch_accepts = 0;
        new_epoch = 1;
        serialized_new = 0;
        bclk_enable = 1;

        // Reacquire, rearm a new packet, and prove that only its exact accepted
        // frames reach the serializer; abandoned FIFO contents cannot reappear.
        repeat (2) @(negedge axi_clk);
        mclk_locked = 1;
        wait (lock_sync[1]);
        @(posedge axi_clk);
        #1;
        if (tx_reset) $fatal(1, "reset remained asserted after lock reacquisition");
        wait (status[27]);
        control = 32'h80000000 | 24'd4;
        wait (status[27]);
        repeat (3) @(negedge axi_clk);
        for (i = 0; i < 4; i = i + 1)
            send_frame(32'h62000000 + i, i == 3);
        if (epoch_accepts != 4 || total_accepts != 261)
            $fatal(1, "new epoch acceptance count mismatch epoch=%0d total=%0d",
                   epoch_accepts, total_accepts);
        wait (dac_play);
        if (status[24] || status[25] || status[26] || status[23:0] != 0)
            $fatal(1, "new packet exposed phantom terminal/count state: %08x", status);
        dac_unmuted = 1;
        wait (status[23:0] == 4);
        #1;
        if (serialized_new != 4 || status[24] || status[25] || status[26])
            $fatal(1, "serializer payload/accounting mismatch serialized=%0d status=%08x",
                   serialized_new, status);
        $display("PASS W0_TX_RESET stage_async_assert_sync_release lock_loss_stall accepted_old=257 accepted_new=4 serialized_new=4 total=261 status=%08x",
                 status);
        $finish;
    end

    initial begin
        #2000000;
        $fatal(1, "W0 TX reset directed test timeout");
    end
endmodule

`default_nettype wire
