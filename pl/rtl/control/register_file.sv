`default_nettype none
module register_file #(
    parameter logic [31:0] IP_ID = 32'hxxxxxxxx,
    parameter logic [31:0] ABI_VERSION = 32'hxxxxxxxx,
    parameter logic [31:0] BUILD_ID = 32'hxxxxxxxx,
    parameter logic [31:0] CONFIG_ID = 32'hxxxxxxxx,
    parameter bit T5_PANEL_CACHE = 1'b0
) (
    input wire logic clk_compute, rst_compute,
    input wire logic wr_commit,
    input wire logic [31:0] wr_addr, wr_data,
    input wire logic [3:0] wr_strb,
    output logic [1:0] wr_resp,
    input wire logic rd_capture,
    input wire logic [31:0] rd_addr,
    output logic [31:0] rd_data,
    output logic [1:0] rd_resp,
    input wire logic busy, start_allowed,
    input wire logic [2:0] irq_status,
    input wire logic [31:0] active_tag, in_bytes, out_bytes, error_code,
    input wire logic [31:0] cycles_lo, cycles_hi_snapshot,
    output logic start, abort,
    output logic [2:0] clear_mask, irq_enable,
    output logic read_cycles_lo,
    output logic [31:0] block_id, shape_id, work_id, host_tag,
    output logic [31:0] expect_in_bytes, expect_out_bytes,
    input wire logic [31:0] panel_gen_lo_addr, panel_gen_hi_addr,
    input wire logic panel_drop_binding,
    output logic [63:0] panel_generation,
    output logic panel_rebind
);
    import m6_control_params_pkg::*;
    logic [31:0] byte_mask;
    logic write_ok;
    logic panel_pending, panel_bound;
    logic [31:0] panel_low_q;
    logic panel_wr_lo, panel_wr_hi, panel_rd_lo, panel_rd_hi;
    assign panel_wr_lo = T5_PANEL_CACHE && wr_addr == panel_gen_lo_addr;
    assign panel_wr_hi = T5_PANEL_CACHE && wr_addr == panel_gen_hi_addr;
    assign panel_rd_lo = T5_PANEL_CACHE && rd_addr == panel_gen_lo_addr;
    assign panel_rd_hi = T5_PANEL_CACHE && rd_addr == panel_gen_hi_addr;
    assign panel_rebind = wr_commit && panel_wr_lo && !busy && wr_strb == 4'hf;
    always_comb begin
        byte_mask = {{8{wr_strb[3]}}, {8{wr_strb[2]}}, {8{wr_strb[1]}}, {8{wr_strb[0]}}};
        write_ok = 1'b0;
        case (wr_addr)
            REG_COMMAND: write_ok = (wr_strb == 4'hf) && !(|(wr_data & ~MASK_COMMAND)) &&
                                     ((wr_data & (CMD_START | CMD_ABORT)) != (CMD_START | CMD_ABORT)) &&
                                     (!(|(wr_data & CMD_START)) || (start_allowed && (!T5_PANEL_CACHE || panel_bound)));
            REG_IRQ_STATUS: write_ok = (wr_strb == 0) || (!busy && !(|(wr_data & byte_mask & ~MASK_IRQ_STATUS)));
            REG_IRQ_ENABLE: write_ok = (wr_strb == 0) || !(|(wr_data & byte_mask & ~MASK_IRQ_ENABLE));
            REG_BLOCK_ID, REG_SHAPE_ID, REG_WORK_ID, REG_HOST_TAG, REG_EXPECT_IN_BYTES, REG_EXPECT_OUT_BYTES:
                write_ok = (wr_strb == 0) || !busy;
            default: write_ok = 1'b0;
        endcase
        if (panel_wr_lo) write_ok = !busy && wr_strb == 4'hf;
        if (panel_wr_hi)
            write_ok = !busy && wr_strb == 4'hf && panel_pending && (|{wr_data, panel_low_q});
        wr_resp = write_ok ? 2'b00 : 2'b10;
        start = wr_commit && write_ok && wr_addr == REG_COMMAND && (|(wr_data & CMD_START));
        clear_mask = (wr_commit && write_ok && wr_addr == REG_IRQ_STATUS) ? (wr_data[2:0] & byte_mask[2:0]) : 3'b0;
        read_cycles_lo = rd_capture && (rd_addr == REG_ELAPSED_CYCLES_LO);
        rd_data = 32'b0;
        rd_resp = 2'b00;
        case (rd_addr)
            REG_IP_ID: rd_data = IP_ID;
            REG_ABI_VERSION: rd_data = ABI_VERSION;
            REG_BUILD_ID: rd_data = BUILD_ID;
            REG_CONFIG_ID: rd_data = CONFIG_ID;
            REG_STATUS: rd_data = {28'b0, irq_status[2], irq_status[1], irq_status[0], busy};
            REG_IRQ_STATUS: rd_data = {29'b0, irq_status};
            REG_IRQ_ENABLE: rd_data = {29'b0, irq_enable};
            REG_BLOCK_ID: rd_data = block_id;
            REG_SHAPE_ID: rd_data = shape_id;
            REG_WORK_ID: rd_data = work_id;
            REG_HOST_TAG: rd_data = host_tag;
            REG_EXPECT_IN_BYTES: rd_data = expect_in_bytes;
            REG_EXPECT_OUT_BYTES: rd_data = expect_out_bytes;
            REG_ACTIVE_TAG: rd_data = active_tag;
            REG_IN_BYTES_ACCEPTED: rd_data = in_bytes;
            REG_OUT_BYTES_ACCEPTED: rd_data = out_bytes;
            REG_ERROR_CODE: rd_data = error_code;
            REG_ELAPSED_CYCLES_LO: rd_data = cycles_lo;
            REG_ELAPSED_CYCLES_HI: rd_data = cycles_hi_snapshot;
            default: begin rd_resp = 2'b10; rd_data = 32'b0; end
        endcase
        if (panel_rd_lo || panel_rd_hi) begin
            rd_resp = 2'b00;
            rd_data = panel_rd_lo ? panel_generation[31:0] : panel_generation[63:32];
        end
    end
    // A legal ABORT has no dependency on START eligibility.
    assign abort = wr_commit && wr_addr == REG_COMMAND && wr_strb == 4'hf && wr_data == CMD_ABORT;
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            irq_enable <= 0;
            block_id <= 0; shape_id <= 0; work_id <= 0; host_tag <= 0;
            expect_in_bytes <= 0; expect_out_bytes <= 0;
        end else if (wr_commit && write_ok) begin
            case (wr_addr)
                REG_IRQ_ENABLE: irq_enable <= (irq_enable & ~byte_mask[2:0]) | (wr_data[2:0] & byte_mask[2:0]);
                REG_BLOCK_ID: block_id <= (block_id & ~byte_mask) | (wr_data & byte_mask);
                REG_SHAPE_ID: shape_id <= (shape_id & ~byte_mask) | (wr_data & byte_mask);
                REG_WORK_ID: work_id <= (work_id & ~byte_mask) | (wr_data & byte_mask);
                REG_HOST_TAG: host_tag <= (host_tag & ~byte_mask) | (wr_data & byte_mask);
                REG_EXPECT_IN_BYTES: expect_in_bytes <= (expect_in_bytes & ~byte_mask) | (wr_data & byte_mask);
                REG_EXPECT_OUT_BYTES: expect_out_bytes <= (expect_out_bytes & ~byte_mask) | (wr_data & byte_mask);
                default: ;
            endcase
        end
    end
    always_ff @(posedge clk_compute) begin
        if (rst_compute) begin
            panel_generation <= 0;
            panel_low_q <= 0;
            panel_bound <= 1'b0;
            panel_pending <= 1'b0;
        end else if (T5_PANEL_CACHE) begin
            if (panel_drop_binding) begin
                panel_bound <= 1'b0;
                panel_pending <= 1'b0;
            end else if (panel_rebind) begin
                panel_low_q <= wr_data;
                panel_bound <= 1'b0;
                panel_pending <= 1'b1;
            end else if (wr_commit && write_ok && panel_wr_hi) begin
                panel_generation <= {wr_data, panel_low_q};
                panel_bound <= 1'b1;
                panel_pending <= 1'b0;
            end
        end
    end
endmodule
`default_nettype wire
