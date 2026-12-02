// One driver-authorized pair of spans. Internal ACK retires a block only.
module matrix_w0_extent (
    input logic clk, rstn, start, cancel, ack,
    input logic [31:0] src, dst, length,
    output logic done, offline,
    output logic block_start, block_ack,
    output logic [31:0] block_src, block_dst,
    output logic [4:0] block_beats,
    input logic block_done, block_offline
);
    typedef enum logic [2:0] {IDLE, ISSUE, WAIT_BLOCK, COMPLETE, ISOLATED} state_t;
    state_t state;
    logic [31:0] remaining;
    wire [32:0] src_end = {1'b0,src}+length;
    wire [32:0] dst_end = {1'b0,dst}+length;
    wire legal = length!=0 && (src[2:0]|dst[2:0]|length[2:0])==0 &&
                 src_end<=33'h100000000 && dst_end<=33'h100000000 &&
                 (src_end<=dst || dst_end<=src);
    wire [9:0] src_room = 10'd512 - {1'b0,block_src[11:3]};
    wire [9:0] dst_room = 10'd512 - {1'b0,block_dst[11:3]};
    always @* begin
        block_beats = remaining>=128 ? 5'd16 : remaining[7:3];
        if (src_room<block_beats) block_beats=src_room[4:0];
        if (dst_room<block_beats) block_beats=dst_room[4:0];
    end
    wire [7:0] advance = {block_beats,3'b0};
    assign block_start = state==ISSUE && !cancel && !block_offline;
    assign block_ack = state==WAIT_BLOCK && block_done && !cancel && !block_offline;
    assign done = state==COMPLETE;
    assign offline = state==ISOLATED || block_offline;
    always_ff @(posedge clk) begin
        if (!rstn) state<=IDLE;
        else if (block_offline || (cancel && (state==ISSUE || state==WAIT_BLOCK)))
            state<=ISOLATED;
        else case (state)
            IDLE: if (start) begin
                block_src<=src;
                block_dst<=dst;
                remaining<=length;
                state<=legal && !cancel ? ISSUE : ISOLATED;
            end
            ISSUE: state<=WAIT_BLOCK;
            WAIT_BLOCK: if (block_done) begin
                remaining<=remaining-advance;
                block_src<=block_src+advance;
                block_dst<=block_dst+advance;
                state<=remaining==advance ? COMPLETE : ISSUE;
            end
            COMPLETE: if (ack) state<=IDLE;
            default: state<=ISOLATED;
        endcase
    end
endmodule
