// Single-job control above M6 paths. c_retired is a qualified writeback witness:
// all expected private-C bytes and matching S2MM statuses have retired.
module matrix_w0_job_terminal(
    input logic clk,rstn,start,cancel,ack,input logic [63:0] generation,
    input logic input_retired,c_retired,path_fault,
    output logic launch,stop,irq,done,offline,output logic [63:0] active_generation
);
    typedef enum logic [1:0] {READY,BUSY,COMPLETE,ISOLATED} state_t;
    state_t state;
    logic seen_input,seen_c;
    assign done=state==COMPLETE;
    assign offline=state==ISOLATED;
    assign stop=offline || (state==BUSY && (cancel || path_fault));
    always_ff @(posedge clk) begin
        if(!rstn) begin
            state<=READY; irq<=0; launch<=0; active_generation<=0;
            seen_input<=0; seen_c<=0;
        end else begin
            launch<=0;
            case(state)
            READY: if(start) begin
                if(generation<=active_generation || cancel || path_fault || input_retired || c_retired) begin
                    state<=ISOLATED;irq<=1;
                end else begin
                    active_generation<=generation;launch<=1;state<=BUSY;
                    seen_input<=0;seen_c<=0;
                end
            end
            BUSY: begin
                if(input_retired) seen_input<=1;
                if(c_retired) seen_c<=1;
                if(cancel || path_fault) begin state<=ISOLATED;irq<=1;end
                else if((input_retired || seen_input) && (c_retired || seen_c)) begin
                    state<=COMPLETE;irq<=1;
                end
            end
            COMPLETE: if(ack) begin state<=READY;irq<=0;end
            ISOLATED: if(ack) irq<=0;
            endcase
        end
    end
endmodule
