module capture_status_snapshot #(parameter integer INDEX_BITS = 64) (
    input logic src_clk, src_rst_n, ctl_clk, ctl_rst_n,
    input logic [INDEX_BITS-1:0] source_count, drop_count, first_gap_index,
    input logic saturated,
    input logic [63:0] epoch,
    input logic req_valid,
    input logic [63:0] req_id,
    input logic rsp_ready, cancel,
    output logic req_ready, rsp_valid,
    output logic [63:0] rsp_id, rsp_epoch,
    output logic [INDEX_BITS-1:0] rsp_source_count, rsp_drop_count, rsp_first_gap_index,
    output logic rsp_saturated
);
    logic request, ack, canceled, qualified;
    (* ASYNC_REG = "TRUE" *) logic [1:0] req_sync, ack_sync;
    logic [64 + 3*INDEX_BITS:0] snapshot;
    typedef enum logic [2:0] {IDLE, WAIT_ASSERT, SAMPLE, PRESENT, WAIT_CLEAR} phase_t;
    phase_t phase;

    always_ff @(posedge src_clk or negedge src_rst_n) begin
        if (!src_rst_n) begin
            req_sync <= '0;
            ack <= 1'b0;
            snapshot <= '0;
        end else begin
            req_sync <= {req_sync[0], request};
            if (req_sync[1] && !ack) begin
                snapshot <= {epoch, source_count, drop_count, first_gap_index, saturated};
                ack <= 1'b1;
            end else if (!req_sync[1]) begin
                ack <= 1'b0;
            end
        end
    end

    assign req_ready = qualified && phase == IDLE && !cancel;
    assign rsp_valid = phase == PRESENT && !cancel;
    always_ff @(posedge ctl_clk or negedge ctl_rst_n) begin
        if (!ctl_rst_n) begin
            ack_sync <= '0;
            request <= 1'b0;
            canceled <= 1'b0;
            qualified <= 1'b0;
            phase <= IDLE;
            {rsp_id, rsp_epoch, rsp_source_count, rsp_drop_count,
             rsp_first_gap_index, rsp_saturated} <= '0;
        end else begin
            ack_sync <= {ack_sync[0], ack};
            qualified <= 1'b1;
            case (phase)
                IDLE: if (req_valid && req_ready) begin
                    rsp_id <= req_id;
                    canceled <= 1'b0;
                    request <= 1'b1;
                    phase <= WAIT_ASSERT;
                end
                WAIT_ASSERT: begin
                    if (cancel) canceled <= 1'b1;
                    if (ack_sync[1]) phase <= SAMPLE;
                end
                SAMPLE: begin
                    if (canceled || cancel) begin
                        request <= 1'b0;
                        phase <= WAIT_CLEAR;
                    end else begin
                        {rsp_epoch, rsp_source_count, rsp_drop_count,
                         rsp_first_gap_index, rsp_saturated} <= snapshot;
                        phase <= PRESENT;
                    end
                end
                PRESENT: if (rsp_ready || cancel) begin
                    request <= 1'b0;
                    phase <= WAIT_CLEAR;
                end
                WAIT_CLEAR: if (!ack_sync[1]) phase <= IDLE;
                default: phase <= IDLE;
            endcase
        end
    end
endmodule
