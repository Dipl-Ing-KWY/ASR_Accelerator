`default_nettype none

module result_store (
    input  logic        clk_compute,
    input  logic        rst_compute,
    input  logic        cancel,
    input  logic        start_valid,
    output logic        start_ready,
    input  logic [31:0] start_tag,
    input  logic [15:0] start_m_valid,
    input  logic [15:0] start_n_valid,
    input  logic        result_valid,
    output logic        result_ready,
    input  logic [31:0] result_tag,
    input  logic [15:0] result_row,
    input  logic [15:0] result_col,
    input  logic [31:0] result_value,
    input  logic        result_last,
    output logic        all_results_received,
    output logic        all_results_ready,
    output logic [6:0]  result_words,
    input  logic        rd_en,
    input  logic [4:0]  rd_pair_addr,
    output logic        rd_valid,
    output logic [63:0] rd_data,
    input  logic        release_work,
    output logic        fault,
    output logic        quiescent
);

    typedef enum logic [1:0] {ST_IDLE, ST_ACTIVE, ST_STOPPED} state_t;
    state_t state_q;

    logic [31:0] result_mem [0:63];
    logic [31:0] work_tag_q;
    logic [3:0] m_valid_q;
    logic [3:0] n_valid_q;
    logic [6:0] received_count_q;
    logic [6:0] committed_count_q;
    logic [3:0] expected_row_q;
    logic [3:0] expected_col_q;
    logic pending_write_q;
    logic [5:0] pending_addr_q;
    logic [31:0] pending_value_q;
    logic internal_fault_q;
    logic accepted_result;
    logic expected_last;
    logic result_is_legal;
    logic pending_commit;
    logic read_is_legal;
    logic [6:0] total_words;
    logic [6:0] pair_base;

    always_comb begin
        total_words = {3'b0, m_valid_q} * {3'b0, n_valid_q};
        expected_last = (received_count_q == (total_words - 7'd1));
        result_is_legal = (result_tag == work_tag_q) &&
                          (result_row == {12'b0, expected_row_q}) &&
                          (result_col == {12'b0, expected_col_q}) &&
                          (result_last == expected_last);

        start_ready = (state_q == ST_IDLE) && !cancel && !internal_fault_q;
        result_ready = (state_q == ST_ACTIVE) && !cancel && !internal_fault_q &&
                       !all_results_received &&
                       (!pending_write_q || pending_commit);
        accepted_result = result_valid && result_ready;
        pending_commit = pending_write_q && !cancel && !internal_fault_q;

        pair_base = {rd_pair_addr, 1'b0};
        read_is_legal = (state_q == ST_ACTIVE) && all_results_ready &&
                        (pair_base < result_words);
        quiescent = ((state_q == ST_IDLE) || (state_q == ST_STOPPED)) &&
                    !pending_write_q && !rd_valid;
    end

    assign fault = internal_fault_q;

    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            state_q <= ST_IDLE;
            work_tag_q <= '0;
            m_valid_q <= '0;
            n_valid_q <= '0;
            received_count_q <= '0;
            committed_count_q <= '0;
            expected_row_q <= '0;
            expected_col_q <= '0;
            pending_write_q <= 1'b0;
            pending_addr_q <= '0;
            pending_value_q <= '0;
            internal_fault_q <= 1'b0;
            all_results_received <= 1'b0;
            all_results_ready <= 1'b0;
            result_words <= '0;
            rd_valid <= 1'b0;
            rd_data <= '0;
        end else begin
            rd_valid <= 1'b0;

            if (cancel) begin
                state_q <= ST_STOPPED;
                pending_write_q <= 1'b0;
                all_results_received <= 1'b0;
                all_results_ready <= 1'b0;
            end else if (internal_fault_q) begin
                state_q <= ST_STOPPED;
                pending_write_q <= 1'b0;
                internal_fault_q <= 1'b1;
                all_results_received <= 1'b0;
                all_results_ready <= 1'b0;
            end else if (state_q == ST_IDLE) begin
                if (start_valid && start_ready) begin
                    if ((start_m_valid == 0) || (start_m_valid > 8) ||
                        (start_n_valid == 0) || (start_n_valid > 8)) begin
                        state_q <= ST_STOPPED;
                        internal_fault_q <= 1'b1;
                    end else begin
                        state_q <= ST_ACTIVE;
                        work_tag_q <= start_tag;
                        m_valid_q <= start_m_valid[3:0];
                        n_valid_q <= start_n_valid[3:0];
                        received_count_q <= '0;
                        committed_count_q <= '0;
                        expected_row_q <= '0;
                        expected_col_q <= '0;
                        pending_write_q <= 1'b0;
                        all_results_received <= 1'b0;
                        all_results_ready <= 1'b0;
                        result_words <= start_m_valid[6:0] * start_n_valid[6:0];
                    end
                end
            end else if (state_q == ST_ACTIVE) begin
                if (pending_commit) begin
                    result_mem[pending_addr_q] <= pending_value_q;
                    pending_write_q <= 1'b0;
                    committed_count_q <= committed_count_q + 1'b1;
                    if ((committed_count_q + 1'b1) == result_words)
                        all_results_ready <= 1'b1;
                end

                if (accepted_result) begin
                    if (!result_is_legal) begin
                        state_q <= ST_STOPPED;
                        internal_fault_q <= 1'b1;
                        pending_write_q <= 1'b0;
                        all_results_received <= 1'b0;
                        all_results_ready <= 1'b0;
                    end else begin
                        pending_write_q <= 1'b1;
                        pending_addr_q <= received_count_q[5:0];
                        pending_value_q <= result_value;
                        received_count_q <= received_count_q + 1'b1;
                        if ((expected_col_q + 1'b1) == n_valid_q) begin
                            expected_col_q <= '0;
                            expected_row_q <= expected_row_q + 1'b1;
                        end else begin
                            expected_col_q <= expected_col_q + 1'b1;
                        end
                        if (expected_last)
                            all_results_received <= 1'b1;
                    end
                end

                if (result_valid && all_results_received) begin
                    state_q <= ST_STOPPED;
                    internal_fault_q <= 1'b1;
                    pending_write_q <= 1'b0;
                    all_results_received <= 1'b0;
                    all_results_ready <= 1'b0;
                end

                if (rd_en && read_is_legal) begin
                    rd_valid <= 1'b1;
                    rd_data[31:0] <= result_mem[pair_base[5:0]];
                    if ((pair_base + 1'b1) < result_words)
                        rd_data[63:32] <= result_mem[pair_base[5:0] + 1'b1];
                    else
                        rd_data[63:32] <= 32'b0;
                end

                if (release_work && all_results_ready && !rd_en) begin
                    state_q <= ST_IDLE;
                    all_results_received <= 1'b0;
                    all_results_ready <= 1'b0;
                    result_words <= '0;
                end
            end
        end
    end

endmodule

`default_nettype wire
