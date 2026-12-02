// Fixed OUT/FFN3: one 16-word M8 row, one outstanding S2MM command.
// The descriptor owner supplies the validated private 24576-byte lease.
module matrix_private_c_writer(
    input logic clk,rstn,start,cancel,ack,input_done,input_fault,
    input logic [63:0] generation,
    input logic [31:0] c_base,
    input logic result_valid, output logic result_ready,
    input logic [31:0] result_tag,result_value,
    input logic [15:0] result_row,result_col,
    output logic cmd_valid,input logic cmd_ready,output logic [71:0] cmd,
    output logic wr_valid,input logic wr_ready,output logic [63:0] wr_data,
    output logic wr_last,output logic [7:0] wr_keep,
    input logic sts_valid,sts_keep,sts_last,input logic [7:0] sts,
    output logic sts_ready,done,offline);
    typedef enum logic [2:0] {IDLE,COLLECT,COMMAND,DATA,STATUS,JOIN_INPUT,COMPLETE} state_t;
    state_t state;
    logic [63:0] owner;
    logic [31:0] base_q,row_buf[16];
    logic [4:0] tile;
    logic [3:0] row_idx,col_idx,beat,end_beat;
    logic [31:0] addr;
    wire [31:0] row_addr=base_q+((tile[0]*16+row_idx)*192+tile[4:1]*16)*4;
    wire [12:0] page_left=13'd4096-{1'b0,row_addr[11:0]};
    wire abort_job=cancel || input_fault || generation!=owner;
    assign result_ready=state==COLLECT && !offline && !abort_job;
    assign cmd_valid=state==COMMAND;
    assign cmd={4'd0,4'h6,addr,9'h081,16'd0,(end_beat-beat+4'd1),3'd0};
    assign wr_valid=state==DATA;
    assign wr_last=beat==end_beat;
    assign wr_keep=8'hff;
    assign wr_data={row_buf[{beat[2:0],1'b1}],row_buf[{beat[2:0],1'b0}]};
    assign sts_ready=state==STATUS;
    assign done=state==COMPLETE && !offline && !abort_job;
    always_ff @(posedge clk) begin
        if(!rstn) begin state<=IDLE;offline<=0;owner<=0; end
        else if(offline || (state!=IDLE && abort_job)) begin
            offline<=1;
            // Preserve an already offered CMD/data beat through its handshake.
            if ((cmd_valid && cmd_ready) || (wr_valid && wr_ready) ||
                (!cmd_valid && !wr_valid)) state<=IDLE;
        end else case(state)
            IDLE: if(start) begin
                if(cancel || input_fault || c_base[2:0]!=0 || c_base>32'hffffa000)
                    offline<=1;
                else begin owner<=generation;base_q<=c_base;tile<=0;row_idx<=0;col_idx<=0;state<=COLLECT;end
            end
            COLLECT: if(result_valid && result_ready) begin
                if(result_tag!=tile || result_row!=row_idx || result_col!=col_idx) offline<=1;
                else begin
                    row_buf[col_idx]<=result_value;col_idx<=col_idx+1'b1;
                    if(col_idx==15) begin
                        addr<=row_addr;beat<=0;
                        end_beat<=page_left<64 ? (page_left>>3)-1 : 7;
                        state<=COMMAND;
                    end
                end
            end
            COMMAND: if(cmd_ready) state<=DATA;
            DATA: if(wr_ready) begin
                if(wr_last) state<=STATUS;
                else beat<=beat+1'b1;
            end
            STATUS: if(sts_valid) begin
                if(!sts_keep || !sts_last || sts!=8'h86) offline<=1;
                else if(end_beat!=7) begin
                    beat<=end_beat+1'b1;addr<=row_addr+((32'd1+end_beat)<<3);
                    end_beat<=7;state<=COMMAND;
                end else begin
                    row_idx<=row_idx+1'b1;
                    if(row_idx==15) tile<=tile+1'b1;
                    state<=row_idx==15 && tile==23 ? JOIN_INPUT : COLLECT;
                end
            end
            JOIN_INPUT: if(input_done) state<=COMPLETE;
            COMPLETE: if(ack) state<=IDLE;
            default: offline<=1;
        endcase
    end
endmodule
