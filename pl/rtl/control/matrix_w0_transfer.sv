// W0 diagnostic transfer leaf: one aligned, page-contained block (1..16 beats).
// Cold fabric reset only. A local reset is never a lease-release witness.
module matrix_w0_transfer (
    input logic clk, rstn, start, cancel, ack,
    input logic [31:0] src, dst,
    input logic [4:0] beats,
    output logic done, offline,
    output logic rd_cmd_valid, wr_cmd_valid,
    input logic rd_cmd_ready, wr_cmd_ready,
    output logic [71:0] rd_cmd, wr_cmd,
    input logic rd_valid, rd_last,
    input logic [63:0] rd_data,
    input logic [7:0] rd_keep,
    output logic rd_ready, wr_valid, wr_last,
    output logic [63:0] wr_data,
    output logic [7:0] wr_keep,
    input logic wr_ready,
    input logic rd_sts_valid, wr_sts_valid,
    input logic [7:0] rd_sts, wr_sts,
    input logic rd_sts_keep, rd_sts_last, wr_sts_keep, wr_sts_last,
    output logic rd_sts_ready, wr_sts_ready
);
    typedef enum logic [2:0] {IDLE, READ_CMD, READ_PAYLOAD, WRITE_CMD,
                              WRITE_PAYLOAD, COMPLETE, ISOLATED} state_t;
    state_t state;
    logic [31:0] read_base, write_base;
    logic [4:0] count, received, sent;
    logic read_status_seen;
    logic [63:0] buffer_words [0:15];
    wire [22:0] btt = {15'd0,count,3'b0};
    wire [32:0] extent = {25'd0,beats,3'b0};
    wire [32:0] src_end = {1'b0,src} + extent;
    wire [32:0] dst_end = {1'b0,dst} + extent;
    wire legal = beats != 0 && beats <= 16 && src[2:0]==0 && dst[2:0]==0 &&
                 src[11:0]+extent <= 4096 && dst[11:0]+extent <= 4096 &&
                 (src_end <= {1'b0,dst} || dst_end <= {1'b0,src});
    assign rd_cmd = {8'h05,read_base,8'h40,1'b1,btt};
    assign wr_cmd = {8'h06,write_base,8'h40,1'b1,btt};
    assign rd_cmd_valid = state == READ_CMD;
    assign wr_cmd_valid = state == WRITE_CMD;
    assign rd_ready = state == READ_PAYLOAD && received < count;
    assign rd_sts_ready = state == READ_PAYLOAD;
    assign wr_valid = state == WRITE_PAYLOAD && sent < count;
    assign wr_data = buffer_words[sent[3:0]];
    assign wr_keep = 8'hff;
    assign wr_last = sent+1'b1 == count;
    assign wr_sts_ready = state == WRITE_PAYLOAD;
    assign done = state == COMPLETE && !offline;
    wire take_read = rd_ready && rd_valid;
    wire take_write = wr_valid && wr_ready;
    wire read_end = received==count || (take_read && received+1'b1==count);
    wire write_end = sent==count || (take_write && wr_last);
    wire bad_read = (take_read && (rd_keep!=8'hff || rd_last!=(received+1'b1==count))) ||
                    (rd_sts_valid && (read_status_seen || rd_sts!=8'h85 || !rd_sts_keep || !rd_sts_last));

    always_ff @(posedge clk) begin
        if (!rstn) begin
            state <= IDLE;
            offline <= 0;
            received <= 0;
            sent <= 0;
            count <= 0;
            read_status_seen <= 0;
        end else begin
            if (cancel && state!=IDLE && state!=COMPLETE) offline <= 1;
            case (state)
                IDLE: if (start) begin
                    if (!legal || cancel) begin
                        offline <= 1;
                        state <= ISOLATED;
                    end else begin
                        read_base <= src;
                        write_base <= dst;
                        count <= beats;
                        received <= 0;
                        sent <= 0;
                        read_status_seen <= 0;
                        state <= READ_CMD;
                    end
                end
                READ_CMD: if (rd_cmd_ready) state <= READ_PAYLOAD;
                READ_PAYLOAD: begin
                    if (take_read) begin
                        buffer_words[received[3:0]] <= rd_data;
                        received <= received+1'b1;
                    end
                    if (rd_sts_valid) read_status_seen <= 1;
                    if (bad_read || offline || cancel) begin
                        offline <= 1;
                        state <= ISOLATED;
                    end else if (read_end && (read_status_seen || rd_sts_valid))
                        state <= WRITE_CMD;
                end
                WRITE_CMD: if (wr_cmd_ready) state <= WRITE_PAYLOAD;
                WRITE_PAYLOAD: begin
                    if (take_write) sent <= sent+1'b1;
                    if (wr_sts_valid) begin
                        if (!write_end || wr_sts!=8'h86 || !wr_sts_keep || !wr_sts_last)
                            offline <= 1;
                        if (write_end) begin
                            if (offline || cancel || wr_sts!=8'h86 || !wr_sts_keep || !wr_sts_last)
                                state <= ISOLATED;
                            else state <= COMPLETE;
                        end
                    end else if (offline && write_end) state <= ISOLATED;
                end
                COMPLETE: if (ack) state <= IDLE;
                default: state <= ISOLATED;
            endcase
        end
    end
endmodule
