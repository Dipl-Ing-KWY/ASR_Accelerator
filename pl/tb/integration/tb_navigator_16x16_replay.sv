`timescale 1ns/1ps
module tb_navigator_16x16_replay #(
    parameter bit MAC_PIPELINE = 1'b0,
    parameter bit BROADCAST_OPERANDS = 1'b0
);
    import m6_control_params_pkg::*;
    localparam integer OUT_BYTES = 1024;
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
    navigator_projection_core #(.MAC_PIPELINE(MAC_PIPELINE), .BROADCAST_OPERANDS(BROADCAST_OPERANDS)) dut (.*);
    assign abort_commit = dut.abort_commit_active;
    assign result_read_valid = dut.projection.rd_valid;

    reg [7:0] packet[0:250000];
    reg [31:0] golden[0:1023];
    string filename;
    integer packet_offset[0:1];
    integer golden_offset[0:1];
    integer packet_bytes[0:1];
    integer selector_block[0:1];
    integer selector_work[0:1];
    integer selector_count=0;
    integer plusarg_value;

    task automatic write_reg(input [31:0] addr, data, input [1:0] expected=0);
        @(negedge clk_compute);
        s_axi_awaddr=addr; s_axi_wdata=data; s_axi_awvalid=1; s_axi_wvalid=1;
        do @(posedge clk_compute); while (!(s_axi_awready && s_axi_wready));
        @(negedge clk_compute); s_axi_awvalid=0; s_axi_wvalid=0;
        while (!s_axi_bvalid) @(negedge clk_compute);
        if (s_axi_bresp !== expected) $fatal(1,"AXIL write %h response %h expected %h",addr,s_axi_bresp,expected);
        s_axi_bready=1; @(negedge clk_compute); s_axi_bready=0;
    endtask

    task automatic check_reg(input [31:0] addr, expected, input [1:0] response=0);
        @(negedge clk_compute); s_axi_araddr=addr; s_axi_arvalid=1;
        do @(posedge clk_compute); while (!s_axi_arready);
        @(negedge clk_compute); s_axi_arvalid=0;
        while (!s_axi_rvalid) @(negedge clk_compute);
        if (s_axi_rresp !== response || s_axi_rdata !== expected)
            $fatal(1,"AXIL read %h: got %h expected %h response %h",addr,s_axi_rdata,expected,s_axi_rresp);
        s_axi_rready=1; @(negedge clk_compute); s_axi_rready=0;
    endtask

    task automatic reset_core;
        @(negedge clk_compute); rst_compute=1;
        repeat (3) @(negedge clk_compute);
        rst_compute=0; repeat (3) @(negedge clk_compute);
        check_reg(REG_STATUS,0);
        write_reg(REG_IRQ_ENABLE,7);
    endtask

    task automatic select_fixture(input integer fixture_id);
        if (fixture_id < 0 || fixture_id >= selector_count) $fatal(1,"bad fixture id");
        write_reg(REG_BLOCK_ID,selector_block[fixture_id]);
        write_reg(REG_SHAPE_ID,1);
        write_reg(REG_WORK_ID,selector_work[fixture_id]);
        write_reg(REG_HOST_TAG,32'h5000 + fixture_id);
        write_reg(REG_EXPECT_IN_BYTES,packet_bytes[fixture_id]);
        write_reg(REG_EXPECT_OUT_BYTES,OUT_BYTES);
        write_reg(REG_COMMAND,CMD_START);
        check_reg(REG_ACTIVE_TAG,32'h5000 + fixture_id);
    endtask

    task automatic send_fixture(input integer fixture_id, input bit short_packet);
        integer bytes_to_send;
        bytes_to_send=short_packet ? 8 : packet_bytes[fixture_id];
        @(negedge clk_compute);
        for (integer b=0; b<bytes_to_send; b=b+8) begin
            s_axis_tvalid=1;
            s_axis_tlast=short_packet || b+8==bytes_to_send;
            for (integer lane=0; lane<8; lane=lane+1)
                s_axis_tdata[8*lane+:8]=packet[packet_offset[fixture_id]+b+lane];
            do @(posedge clk_compute); while (!s_axis_tready);
            @(negedge clk_compute);
        end
        s_axis_tvalid=0; s_axis_tlast=0;
    endtask

    task automatic complete_fixture(input integer fixture_id);
        integer base, word_index;
        base=golden_offset[fixture_id];
        for (word_index=0; word_index<OUT_BYTES/8; word_index=word_index+1) begin
            while (!m_axis_tvalid) @(negedge clk_compute);
            repeat (3) begin
                if (irq || !m_axis_tvalid || m_axis_tkeep !== 8'hff ||
                    m_axis_tlast !== (word_index==OUT_BYTES/8-1) ||
                    m_axis_tdata !== {golden[base+2*word_index+1],golden[base+2*word_index]})
                    $fatal(1,"AXIS payload/backpressure mismatch fixture=%0d word=%0d got=%h expected=%h keep=%h last=%b",fixture_id,word_index,m_axis_tdata,{golden[base+2*word_index+1],golden[base+2*word_index]},m_axis_tkeep,m_axis_tlast);
                @(negedge clk_compute);
            end
            m_axis_tready=1; @(negedge clk_compute); m_axis_tready=0;
        end
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_DONE);
        check_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_ERROR_CODE,ERR_NONE);
        check_reg(REG_IN_BYTES_ACCEPTED,packet_bytes[fixture_id]);
        check_reg(REG_OUT_BYTES_ACCEPTED,OUT_BYTES);
        write_reg(REG_IRQ_STATUS,IRQ_DONE);
        check_reg(REG_STATUS,0);
        if (irq) $fatal(1,"IRQ did not clear");
    endtask

    initial begin
        if (!$value$plusargs("packet=%s",filename)) $fatal(1,"missing packet fixture");
        $readmemh(filename,packet);
        if (!$value$plusargs("gold=%s",filename)) $fatal(1,"missing golden fixture");
        $readmemh(filename,golden);
        if (!$value$plusargs("count=%d",selector_count) || selector_count!=2) $fatal(1,"fixture count must be 2");
        for (integer i=0; i<selector_count; i=i+1) begin
            if (!$value$plusargs($sformatf("p%0d=%%d",i),plusarg_value)) $fatal(1,"missing p%0d",i);
            packet_offset[i]=plusarg_value;
            if (!$value$plusargs($sformatf("g%0d=%%d",i),plusarg_value)) $fatal(1,"missing g%0d",i);
            golden_offset[i]=plusarg_value;
            if (!$value$plusargs($sformatf("n%0d=%%d",i),plusarg_value)) $fatal(1,"missing n%0d",i);
            packet_bytes[i]=plusarg_value;
            if (!$value$plusargs($sformatf("b%0d=%%d",i),plusarg_value)) $fatal(1,"missing b%0d",i);
            selector_block[i]=plusarg_value;
            if (!$value$plusargs($sformatf("w%0d=%%d",i),plusarg_value)) $fatal(1,"missing w%0d",i);
            selector_work[i]=plusarg_value;
        end
        reset_core();
        check_reg(REG_CONFIG_ID,CONFIG_ID);

        // Representative first work from both original projections.
        for (integer fixture=0; fixture<2; fixture=fixture+1) begin
            select_fixture(fixture);
            send_fixture(fixture,0);
            complete_fixture(fixture);
        end
        $display("PASS 16x16 OUT/FFN3 M6 selection, full output bytes, stalled AXIS and IRQ");

        // A short packet with early TLAST must produce an input fault and no output.
        select_fixture(1); send_fixture(1,1);
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ERROR);
        check_reg(REG_IRQ_STATUS,IRQ_ERROR);
        check_reg(REG_ERROR_CODE,ERR_M7_INPUT);
        check_reg(REG_IN_BYTES_ACCEPTED,8);
        check_reg(REG_OUT_BYTES_ACCEPTED,0);
        write_reg(REG_IRQ_STATUS,IRQ_ERROR);
        reset_core();
        select_fixture(0); send_fixture(0,0); complete_fixture(0);
        $display("PASS early-TLAST rejection, coordinated reset and first-work recovery");

        // Align ABORT commit with a synchronous result RAM response and prove no fresh beat escapes.
        select_fixture(1); send_fixture(1,0);
        while (!m_axis_tvalid) @(negedge clk_compute);
        m_axis_tready=1; @(negedge clk_compute); m_axis_tready=0;
        s_axi_awaddr=REG_COMMAND; s_axi_wdata=CMD_ABORT; s_axi_awvalid=1; s_axi_wvalid=1;
        @(posedge clk_compute);
        if (!(s_axi_awready && s_axi_wready)) $fatal(1,"ABORT was not captured");
        @(negedge clk_compute); s_axi_awvalid=0; s_axi_wvalid=0;
        @(posedge clk_compute);
        if (!(abort_commit && result_read_valid && !m_axis_tvalid)) $fatal(1,"abort/RAM-response boundary not reached");
        @(negedge clk_compute);
        if (m_axis_tvalid || !s_axi_bvalid || s_axi_bresp!==0) $fatal(1,"new AXIS beat escaped abort commit");
        s_axi_bready=1; @(negedge clk_compute); s_axi_bready=0;
        while (!irq) @(negedge clk_compute);
        check_reg(REG_STATUS,STATUS_ABORTED);
        write_reg(REG_IRQ_STATUS,IRQ_ABORTED);
        $display("PASS abort commit suppresses new output beat");
        reset_core();
        select_fixture(0); send_fixture(0,0); complete_fixture(0);
        $display("PASS Navigator 16x16 replay");
        $finish;
    end

    initial begin
        repeat (250000) @(posedge clk_compute);
        $fatal(1,"watchdog");
    end
endmodule
