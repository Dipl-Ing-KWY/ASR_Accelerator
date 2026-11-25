// S03: the primitive returns one registered word per standard-mode read.
module audio_cdc_fifo #(
    parameter integer INDEX_BITS = 64,
    parameter integer DEPTH = 16,
    parameter bit USE_XPM = 1'b1
) (
    input  logic wr_clk, rd_clk, rst,
    input  logic wr_en,
    input  logic signed [31:0] wr_pcm,
    input  logic [INDEX_BITS-1:0] wr_index,
    output logic wr_full, wr_ready,
    input  logic rd_ready,
    output logic rd_valid,
    output logic signed [31:0] rd_pcm,
    output logic [INDEX_BITS-1:0] rd_index,
    output logic rd_ready_for_capture
);
    localparam integer WIDTH = INDEX_BITS + 32;
    wire full, empty, wr_busy, rd_busy, returned;
    wire [WIDTH-1:0] word_out;
    logic pending = 1'b0;
    logic requested = 1'b0;
    logic [WIDTH-1:0] held_word;
    (* ASYNC_REG = "TRUE" *) logic [1:0] rd_online_wr = '0;
    (* ASYNC_REG = "TRUE" *) logic [1:0] wr_online_rd = '0;
    logic wr_initialized = 1'b0;
    logic rd_initialized = 1'b0;

    always_ff @(posedge wr_clk) begin
        if (rst || wr_busy) rd_online_wr <= '0;
        else rd_online_wr <= {rd_online_wr[0], rd_initialized};
        wr_initialized <= !rst && !wr_busy && rd_online_wr[1];
    end
    always_ff @(posedge rd_clk) begin
        // Publish independent read-domain initialization. Synchronizing the
        // XPM's own rd_busy launch register here would duplicate its internal
        // reset CDC path and create a reconvergence in the write domain.
        rd_initialized <= !rd_busy;
        if (rd_busy) wr_online_rd <= '0;
        else wr_online_rd <= {wr_online_rd[0], wr_initialized};
    end

    assign wr_ready = !rst && !wr_busy && wr_initialized;
    assign wr_full = full || !wr_ready;
    assign rd_ready_for_capture = !rd_busy && wr_online_rd[1];
    assign rd_valid = rd_ready_for_capture && pending;
    assign {rd_index, rd_pcm} = held_word;
    wire read_word = rd_ready_for_capture && !empty && !requested && !pending;

    always_ff @(posedge rd_clk) begin
        if (!rd_ready_for_capture) begin
            requested <= 1'b0;
            pending <= 1'b0;
        end else begin
            if (read_word) requested <= 1'b1;
            if (rd_valid && rd_ready) pending <= 1'b0;
            if (returned && requested) begin
                held_word <= word_out;
                requested <= 1'b0;
                pending <= 1'b1;
            end
        end
    end

    generate if (USE_XPM) begin : use_vendor_fifo
        xpm_fifo_async #(
            .FIFO_MEMORY_TYPE("auto"), .FIFO_WRITE_DEPTH(DEPTH),
            .WRITE_DATA_WIDTH(WIDTH), .READ_DATA_WIDTH(WIDTH),
            .READ_MODE("std"), .FIFO_READ_LATENCY(1), .CDC_SYNC_STAGES(2),
            .FULL_RESET_VALUE(1), .USE_ADV_FEATURES("1000"), .SIM_ASSERT_CHK(1)
        ) fifo (
            .sleep(1'b0), .rst(rst), .wr_clk(wr_clk), .rd_clk(rd_clk),
            .wr_en(wr_en && !wr_full), .din({wr_index, wr_pcm}), .full(full),
            .rd_en(read_word), .dout(word_out), .empty(empty), .data_valid(returned),
            .wr_rst_busy(wr_busy), .rd_rst_busy(rd_busy),
            .injectsbiterr(1'b0), .injectdbiterr(1'b0),
            .prog_full(), .prog_empty(), .wr_data_count(), .rd_data_count(),
            .overflow(), .underflow(), .almost_full(), .almost_empty(),
            .wr_ack(), .sbiterr(), .dbiterr()
        );
    end else begin : unsupported_backend
        initial $fatal(1, "audio_cdc_fifo requires Vivado XPM");
    end endgenerate

`ifndef SYNTHESIS
    initial begin
        if (INDEX_BITS < 1 || DEPTH < 16 || (DEPTH & (DEPTH - 1)) != 0)
            $fatal(1, "Invalid audio FIFO profile");
    end
`endif
endmodule
