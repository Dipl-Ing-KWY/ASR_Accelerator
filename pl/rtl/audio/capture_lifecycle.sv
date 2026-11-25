module capture_lifecycle (
    input logic clk, rst_n,
    input logic configure, start, stop, clear_fault, cancel,
    input logic profile_valid, dma_armed, dma_stopped, fifo_domains_ready,
    input logic cleanup_done, restart_ready,
    input logic [63:0] requested_epoch,
    input logic source_running, source_quiescent,
    input logic [3:0] fault_in,
    output logic [2:0] state,
    output logic [63:0] active_epoch,
    output logic capture_enable, packet_admit, reset_request, source_stopped,
    output logic fault_valid,
    output logic [3:0] first_fault
);
    localparam logic [2:0] STOPPED = 0, CONFIGURING = 1, ARMED = 2,
                           RUNNING = 3, STOPPING = 4, FAULT = 5;
    logic initialized, cleanup_started, observed_busy;
    wire stopping = state == STOPPING || state == FAULT;
    wire cleanup_complete = cleanup_started && observed_busy && cleanup_done;

    assign capture_enable = (state == ARMED || state == RUNNING) && !cancel;
    assign packet_admit = capture_enable && fault_in == 0 && !stop;
    assign source_stopped = !capture_enable && source_quiescent;
    assign reset_request = cleanup_started && !cleanup_complete;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= STOPPED;
            active_epoch <= 0;
            first_fault <= 0;
            fault_valid <= 1'b0;
            initialized <= 1'b0;
            cleanup_started <= 1'b0;
            observed_busy <= 1'b0;
        end else if (!initialized) begin
            initialized <= 1'b1;
        end else begin
            if (stopping && source_quiescent && dma_stopped && !cleanup_started)
                cleanup_started <= 1'b1;
            if (cleanup_started && !cleanup_done) observed_busy <= 1'b1;

            if (state != STOPPED && state != FAULT && fault_in != 0) begin
                state <= FAULT;
                first_fault <= fault_in;
                fault_valid <= 1'b1;
            end else if (!stopping && state != STOPPED && (cancel || stop)) begin
                state <= STOPPING;
            end else if (stopping) begin
                if (cleanup_complete && dma_stopped && source_quiescent &&
                    (state == STOPPING || (clear_fault && restart_ready && !cancel))) begin
                    state <= STOPPED;
                    fault_valid <= 1'b0;
                    first_fault <= 0;
                    cleanup_started <= 1'b0;
                    observed_busy <= 1'b0;
                end
            end else if (state == STOPPED && configure && !cancel && !stop &&
                         profile_valid && dma_stopped && cleanup_done && restart_ready) begin
                active_epoch <= requested_epoch;
                state <= CONFIGURING;
            end else if (state == CONFIGURING && start && profile_valid &&
                         dma_armed && fifo_domains_ready && restart_ready) begin
                state <= ARMED;
            end else if (state == ARMED && source_running) begin
                state <= RUNNING;
            end
        end
    end
endmodule
