`timescale 1ns/1ps

// Contract-level test for the supported Vivado XPM backend.  This is kept
// separate from the Icarus leaf tests because those do not elaborate vendor
// XPM simulation models.
module tb_audio_cdc_fifo_xpm;
    localparam integer INDEX_BITS = 8;
    localparam integer DEPTH = 16;

    logic wr_clk = 1'b0;
    logic rd_clk = 1'b0;
    logic rst = 1'b1;
    logic wr_en = 1'b0;
    logic signed [31:0] wr_pcm = '0;
    logic [INDEX_BITS-1:0] wr_index = '0;
    wire wr_full, wr_ready;
    logic rd_ready = 1'b0;
    wire rd_valid;
    wire signed [31:0] rd_pcm;
    wire [INDEX_BITS-1:0] rd_index;
    wire rd_ready_for_capture;

    integer read_mode = 0;
    integer pre_reset_reads = 0;
    integer post_reset_reads = 0;
    integer accepted_count = 0;
    integer i;

    always #5 wr_clk = ~wr_clk;
    initial begin
        #2;
        forever #7 rd_clk = ~rd_clk;
    end

    audio_cdc_fifo #(
        .INDEX_BITS(INDEX_BITS), .DEPTH(DEPTH), .USE_XPM(1'b1)
    ) dut (
        .wr_clk(wr_clk), .rd_clk(rd_clk), .rst(rst),
        .wr_en(wr_en), .wr_pcm(wr_pcm), .wr_index(wr_index),
        .wr_full(wr_full), .wr_ready(wr_ready),
        .rd_ready(rd_ready), .rd_valid(rd_valid),
        .rd_pcm(rd_pcm), .rd_index(rd_index),
        .rd_ready_for_capture(rd_ready_for_capture)
    );

    always @(posedge rd_clk) begin
        if (rd_valid && rd_ready) begin
            if (read_mode == 1) begin
                if (pre_reset_reads >= accepted_count)
                    $fatal(1, "unexpected extra pre-reset FIFO word");
                if (rd_pcm !== (32'h81000000 + pre_reset_reads) ||
                    rd_index !== (8'h40 + pre_reset_reads))
                    $fatal(1, "pre-reset FIFO word %0d mismatch: pcm=%h index=%h",
                           pre_reset_reads, rd_pcm, rd_index);
                pre_reset_reads = pre_reset_reads + 1;
            end else if (read_mode == 2) begin
                if (post_reset_reads != 0 || rd_pcm !== 32'h13579bdf ||
                    rd_index !== 8'he1)
                    $fatal(1, "post-reset FIFO exposed stale/wrong word: pcm=%h index=%h",
                           rd_pcm, rd_index);
                post_reset_reads = post_reset_reads + 1;
            end else begin
                $fatal(1, "FIFO read handshake outside a checked phase");
            end
        end
    end

    task automatic tick_wr;
        begin
            @(posedge wr_clk);
            #1;
        end
    endtask

    task automatic write_word(input logic [31:0] pcm,
                              input logic [INDEX_BITS-1:0] index);
        begin
            @(negedge wr_clk);
            while (!wr_ready || wr_full) @(negedge wr_clk);
            wr_en = 1'b1;
            wr_pcm = pcm;
            wr_index = index;
            @(posedge wr_clk);
            #1;
            wr_en = 1'b0;
        end
    endtask

    initial begin : run_test
        logic [31:0] held_pcm;
        logic [INDEX_BITS-1:0] held_index;

        // XPM reset is synchronous to wr_clk and is held across both domains.
        repeat (6) tick_wr();
        @(negedge wr_clk);
        rst = 1'b0;
        wait (wr_ready && rd_ready_for_capture);
        repeat (3) tick_wr();

        // The adapter may hold one extra returned word while the primitive
        // FIFO refills. Drive a bounded number of writes until the public full
        // indication asserts, then drain exactly the accepted sequence.
        while (!wr_full && accepted_count < DEPTH + 2) begin
            write_word(32'h81000000 + accepted_count,
                       8'h40 + accepted_count);
            accepted_count = accepted_count + 1;
        end
        if (!wr_full)
            $fatal(1, "wr_full did not assert within primitive depth plus adapter slot");
        if (accepted_count < DEPTH || accepted_count > DEPTH + 1)
            $fatal(1, "accepted occupancy outside XPM depth plus one pending slot: %0d",
                   accepted_count);

        // A write while full is asserted is a drop-new attempt and must not
        // alter the old data sequence.
        @(negedge wr_clk);
        wr_en = 1'b1;
        wr_pcm = 32'hdeadbeef;
        wr_index = 8'hfe;
        @(posedge wr_clk);
        #1;
        wr_en = 1'b0;
        repeat (2) tick_wr();
        if (!wr_full)
            $fatal(1, "full deasserted despite stalled reader and full occupancy");

        // Standard-mode XPM read data must remain stable when the consumer
        // stalls after the registered return.
        wait (rd_valid);
        held_pcm = rd_pcm;
        held_index = rd_index;
        repeat (4) begin
            @(posedge rd_clk);
            #1;
            if (!rd_valid || rd_pcm !== held_pcm || rd_index !== held_index)
                $fatal(1, "pending FIFO word changed during read stall");
        end

        read_mode = 1;
        @(negedge rd_clk);
        rd_ready = 1'b1;
        wait (pre_reset_reads == accepted_count);
        @(negedge rd_clk);
        rd_ready = 1'b0;
        repeat (4) begin
            @(posedge rd_clk);
            #1;
            if (rd_valid)
                $fatal(1, "drop-new full write became visible after draining DEPTH words");
        end

        // Prepare a visible stalled return, then reset with FIFO contents in
        // flight. Both readiness outputs must stay low until both sides have
        // completed reset qualification.
        write_word(32'h11111111, 8'h91);
        write_word(32'h22222222, 8'h92);
        write_word(32'h33333333, 8'h93);
        wait (rd_valid);
        @(negedge wr_clk);
        rst = 1'b1;
        wr_en = 1'b0;
        repeat (5) tick_wr();
        repeat (3) begin
            @(posedge rd_clk);
            #1;
            if (rd_valid || rd_ready_for_capture)
                $fatal(1, "read side presented or qualified data during reset");
        end
        if (wr_ready)
            $fatal(1, "write side reported ready while reset was asserted");

        read_mode = 2;
        @(negedge wr_clk);
        rst = 1'b0;
        wait (wr_ready && rd_ready_for_capture);
        write_word(32'h13579bdf, 8'he1);
        rd_ready = 1'b1;
        wait (post_reset_reads == 1);
        @(negedge rd_clk);
        rd_ready = 1'b0;
        repeat (4) begin
            @(posedge rd_clk);
            #1;
            if (rd_valid)
                $fatal(1, "old pre-reset FIFO contents reappeared");
        end

        $display("PASS: M1_S03_FIFO_XPM async clocks/full/drop-new/stall/reset/flush");
        $finish;
    end

    initial begin
        #200000;
        $fatal(1, "FIFO XPM test timeout");
    end
endmodule
