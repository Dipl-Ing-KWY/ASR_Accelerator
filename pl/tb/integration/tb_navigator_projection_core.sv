`timescale 1ns/1ps
module tb_navigator_projection_core;
    import m6_control_params_pkg::*;
    reg clk_compute=0, rst_compute=1;
    always #5 clk_compute=~clk_compute;
    wire irq;
    reg [31:0] s_axi_awaddr=0, s_axi_wdata=0, s_axi_araddr=0;
    reg [2:0] s_axi_awprot=0, s_axi_arprot=0;
    reg [3:0] s_axi_wstrb=4'hf;
    reg s_axi_awvalid=0, s_axi_wvalid=0, s_axi_bready=0, s_axi_arvalid=0, s_axi_rready=0;
    wire s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid;
    wire [1:0] s_axi_bresp, s_axi_rresp;
    wire [31:0] s_axi_rdata;
    reg [63:0] s_axis_tdata=0;
    reg [7:0] s_axis_tkeep=8'hff;
    reg s_axis_tvalid=0, s_axis_tlast=0, m_axis_tready=0;
    wire s_axis_tready, m_axis_tvalid, m_axis_tlast;
    wire [63:0] m_axis_tdata;
    wire [7:0] m_axis_tkeep;
    wire abort_commit, result_read_valid;
`ifdef TEST_NAVIGATOR_BOARD_BRIDGE
    localparam [31:0] BASE=32'h43c00000, FIXTURE=32'hf6000500;
    reg local_reset=0;
    wire [31:0] probe_status;
    navigator_m6_joint_probe #(.AXIL_BASE_ADDR(BASE), .FIXTURE_ID(FIXTURE), .PROJECTION_REPLAY(1)) dut (.*);
    assign abort_commit = dut.projection_replay.core.abort_commit_active;
    assign result_read_valid = dut.projection_replay.core.projection.rd_valid;
`else
    localparam [31:0] BASE=0;
    navigator_projection_core dut (.*);
    assign abort_commit = dut.abort_commit_active;
    assign result_read_valid = dut.projection.rd_valid;
`endif

    reg [7:0] packet[0:119863];
    reg [31:0] golden[0:223];
    string filename;

    task automatic write_reg(input [31:0] addr, data, input [1:0] expected=0);
        @(negedge clk_compute);
        s_axi_awaddr=BASE+addr; s_axi_wdata=data; s_axi_awvalid=1; s_axi_wvalid=1;
        do @(posedge clk_compute); while (!(s_axi_awready && s_axi_wready));
        @(negedge clk_compute);
        s_axi_awvalid=0; s_axi_wvalid=0;
        while (!s_axi_bvalid) @(negedge clk_compute);
        if (s_axi_bresp !== expected) $fatal(1,"AXIL write %h response %h expected %h",addr,s_axi_bresp,expected);
        s_axi_bready=1;
        @(negedge clk_compute); s_axi_bready=0;
    endtask

    task automatic check_reg(input [31:0] addr, expected, input [1:0] response=0);
        @(negedge clk_compute); s_axi_araddr=BASE+addr; s_axi_arvalid=1;
        do @(posedge clk_compute); while (!s_axi_arready);
        @(negedge clk_compute); s_axi_arvalid=0;
        while (!s_axi_rvalid) @(negedge clk_compute);
        if (s_axi_rresp !== response || s_axi_rdata !== expected)
            $fatal(1,"AXIL read %h: got %h expected %h response %h",addr,s_axi_rdata,expected,s_axi_rresp);
        s_axi_rready=1;
        @(negedge clk_compute); s_axi_rready=0;
    endtask

    task automatic reset_core;
        @(negedge clk_compute);
`ifdef TEST_NAVIGATOR_BOARD_BRIDGE
        local_reset=1;
        #1;
        if (probe_status !== (FIXTURE | 32'd1)) $fatal(1,"incorrect local reset readback");
`else
        rst_compute=1;
`endif
        repeat (3) @(negedge clk_compute);
`ifdef TEST_NAVIGATOR_BOARD_BRIDGE
        local_reset=0;
        #1;
        if (probe_status !== FIXTURE) $fatal(1,"incorrect release readback");
`endif
        rst_compute=0;
        repeat (3) @(negedge clk_compute);
        check_reg(REG_STATUS,0);
        write_reg(REG_IRQ_ENABLE,7);
    endtask

    task automatic start_work(input integer block_id, work_id, tag, in_bytes);
        write_reg(REG_BLOCK_ID,block_id);
        write_reg(REG_SHAPE_ID,1);
        write_reg(REG_WORK_ID,work_id);
        write_reg(REG_HOST_TAG,tag);
        write_reg(REG_EXPECT_IN_BYTES,in_bytes);
        write_reg(REG_EXPECT_OUT_BYTES,256);
        write_reg(REG_COMMAND,CMD_START);
        check_reg(REG_ACTIVE_TAG,tag);
    endtask

    task automatic send_packet(input integer offset, bytes, bit wrong_tail);
        @(negedge clk_compute);
        for (integer b=0; b<bytes; b=b+8) begin
            s_axis_tvalid=1;
            s_axis_tlast=wrong_tail || b+8==bytes;
            for (integer lane=0; lane<8; lane=lane+1)
                s_axis_tdata[8*lane+:8]=packet[offset+b+lane];
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute);
        end
        s_axis_tvalid=0; s_axis_tlast=0;
    endtask

    task automatic complete_work(input integer base, in_bytes);
        for (integer word_index=0; word_index<64; word_index=word_index+2) begin
            while (!m_axis_tvalid) @(negedge clk_compute);
            repeat (3) begin
                if (irq || !m_axis_tvalid || m_axis_tkeep !== 8'hff ||
                    m_axis_tlast !== (word_index==62) ||
                    m_axis_tdata !== {golden[base+word_index+1],golden[base+word_index]})
                    $fatal(1,"AXIS output or premature IRQ at word %0d",word_index);
                @(negedge clk_compute);
            end
            m_axis_tready=1;
            @(negedge clk_compute); m_axis_tready=0;
        end
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_DONE);
        check_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_ERROR_CODE,ERR_NONE);
        check_reg(REG_IN_BYTES_ACCEPTED,in_bytes);
        check_reg(REG_OUT_BYTES_ACCEPTED,256);
        write_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_STATUS,0);
        if (irq) $fatal(1,"IRQ did not clear");
    endtask

    initial begin
        if (!$value$plusargs("packet=%s",filename)) $fatal(1,"missing packet fixture");
        $readmemh(filename,packet);
        if (!$value$plusargs("gold=%s",filename)) $fatal(1,"missing golden fixture");
        $readmemh(filename,golden);
        reset_core();
        check_reg(REG_CONFIG_ID,CONFIG_ID);
`ifdef TEST_NAVIGATOR_BOARD_BRIDGE
        check_reg(REG_IP_ID,IP_ID);
        check_reg(32'h10000+REG_IP_ID,0,2);
        check_reg(REG_IP_ID-BASE,0,2);
        write_reg(32'h10000+REG_HOST_TAG,32'hbad,2);
        check_reg(REG_HOST_TAG,0);
        $display("PASS physical base and alias rejection, fixture and GPIO reset readback");
`endif
        start_work(1,0,101,38920); send_packet(0,38920,0); complete_work(0,38920);
        start_work(2,0,102,10248); send_packet(38920,10248,0); complete_work(64,10248);
        $display("PASS joint real out and ffn3, sequential work and physical byte counts");

        start_work(2,0,103,10248); send_packet(38920,10248,0);
        while (!m_axis_tvalid) @(negedge clk_compute);
        write_reg(REG_COMMAND,CMD_ABORT);
        check_reg(REG_STATUS,STATUS_BUSY);
        if (!m_axis_tvalid || m_axis_tdata !== {golden[65],golden[64]} || irq)
            $fatal(1,"abort corrupted or released stalled output early");
        m_axis_tready=1;
        @(negedge clk_compute); m_axis_tready=0;
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ABORTED);
        check_reg(REG_IRQ_STATUS,IRQ_ABORTED);
        check_reg(REG_OUT_BYTES_ACCEPTED,8);
        if (m_axis_tvalid) $fatal(1,"abort fabricated another beat");
        write_reg(REG_IRQ_STATUS,IRQ_ABORTED);
        write_reg(REG_HOST_TAG,999);
        write_reg(REG_COMMAND,CMD_START,2);
        check_reg(REG_STATUS,0);
        check_reg(REG_ACTIVE_TAG,103);
        check_reg(REG_OUT_BYTES_ACCEPTED,8);
        reset_core();
        start_work(2,0,104,10248); send_packet(38920,10248,0); complete_work(64,10248);
        $display("PASS joint abort, actual drain, coordinated reset and first work");

        start_work(2,0,107,10248); send_packet(38920,10248,0);
        while (!m_axis_tvalid) @(negedge clk_compute);
        m_axis_tready=1;
        @(negedge clk_compute); m_axis_tready=0;
        s_axi_awaddr=BASE+REG_COMMAND; s_axi_wdata=CMD_ABORT; s_axi_awvalid=1; s_axi_wvalid=1;
        @(posedge clk_compute);
        if (!(s_axi_awready && s_axi_wready)) $fatal(1,"ABORT write was not captured");
        @(negedge clk_compute); s_axi_awvalid=0; s_axi_wvalid=0;
        @(posedge clk_compute);
        if (!(abort_commit && result_read_valid && !m_axis_tvalid))
            $fatal(1,"test did not align ABORT commit with RAM response");
        @(negedge clk_compute);
        if (m_axis_tvalid || !s_axi_bvalid || s_axi_bresp !== 0)
            $fatal(1,"ABORT commit allowed a new AXIS beat");
        s_axi_bready=1;
        @(negedge clk_compute); s_axi_bready=0;
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ABORTED);
        check_reg(REG_OUT_BYTES_ACCEPTED,8);
        $display("PASS joint abort commit suppresses new beat on RAM response edge");
        reset_core();

        start_work(2,0,105,10248); send_packet(38920,8,1);
        while (!irq) @(negedge clk_compute);
        repeat (4) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ERROR);
        check_reg(REG_IRQ_STATUS,IRQ_ERROR);
        check_reg(REG_ERROR_CODE,ERR_M7_INPUT);
        check_reg(REG_OUT_BYTES_ACCEPTED,0);
        reset_core();
        start_work(2,96,106,10248);
        while (!irq) @(negedge clk_compute);
        repeat (4) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ERROR);
        check_reg(REG_ERROR_CODE,ERR_SELECTION);
        check_reg(REG_IN_BYTES_ACCEPTED,0);
        write_reg(REG_IRQ_STATUS,IRQ_ERROR);
        write_reg(REG_WORK_ID,0);
        write_reg(REG_HOST_TAG,999);
        write_reg(REG_COMMAND,CMD_START,2);
        check_reg(REG_STATUS,0);
        check_reg(REG_ACTIVE_TAG,106);
        $display("PASS joint malformed packet and invalid schedule selection");
        $display("PASS Navigator projection core");
        $finish;
    end

    initial begin
        repeat (45000) @(posedge clk_compute);
        $fatal(1,"watchdog");
    end
endmodule
