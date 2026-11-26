`timescale 1ns/1ps
module tb_ffn_batch;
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
    navigator_projection_core dut (.*);

    reg [7:0] packet[0:999999];
    reg [7:0] golden[0:999999];
    string packet_file, golden_file, cases_file;
    integer cases_fd, scan_rc, block_id, work_id, tag, in_offset, in_bytes, out_offset, out_bytes;
    integer case_count=0, max_block_id=37;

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
            $fatal(1,"AXIL read %h got %h expected %h resp=%h",addr,s_axi_rdata,expected,s_axi_rresp);
        s_axi_rready=1; @(negedge clk_compute); s_axi_rready=0;
    endtask

    task automatic reset_core;
        @(negedge clk_compute); rst_compute=1;
        repeat (3) @(negedge clk_compute);
        rst_compute=0;
        repeat (3) @(negedge clk_compute);
        check_reg(REG_STATUS,0);
        write_reg(REG_IRQ_ENABLE,7);
    endtask

    task automatic start_work(input integer bid, wid, htag, ibytes, obytes);
        write_reg(REG_BLOCK_ID,bid); write_reg(REG_SHAPE_ID,1); write_reg(REG_WORK_ID,wid);
        write_reg(REG_HOST_TAG,htag); write_reg(REG_EXPECT_IN_BYTES,ibytes);
        write_reg(REG_EXPECT_OUT_BYTES,obytes); write_reg(REG_COMMAND,CMD_START);
        check_reg(REG_ACTIVE_TAG,htag);
    endtask

    task automatic send_packet(input integer offset, bytes);
        integer b, lane, valid_bytes;
        begin
            for (b=0; b<bytes; b=b+8) begin
                valid_bytes=(bytes-b>=8) ? 8 : bytes-b;
                @(negedge clk_compute);
                s_axis_tvalid=1; s_axis_tkeep=(1<<valid_bytes)-1; s_axis_tlast=(b+valid_bytes==bytes);
                s_axis_tdata=0;
                for (lane=0; lane<valid_bytes; lane=lane+1) s_axis_tdata[8*lane+:8]=packet[offset+b+lane];
                do @(posedge clk_compute); while (!s_axis_tready);
            end
            @(negedge clk_compute); s_axis_tvalid=0; s_axis_tkeep=8'hff; s_axis_tlast=0;
        end
    endtask

    task automatic receive_result(input integer offset, bytes, input integer accepted_in);
        integer byte_index, cycles, valid_bytes, lane, beat_index;
        reg [63:0] expected_data;
        reg [7:0] expected_keep;
        begin
            for (byte_index=0; byte_index<bytes; byte_index=byte_index+8) begin
                valid_bytes=(bytes-byte_index>=8) ? 8 : bytes-byte_index;
                expected_data=0;
                for (lane=0; lane<valid_bytes; lane=lane+1)
                    expected_data[8*lane+:8]=golden[offset+byte_index+lane];
                expected_keep=(1<<valid_bytes)-1;
                cycles=0;
                while (!m_axis_tvalid) begin
                    @(negedge clk_compute); cycles=cycles+1;
                    if (cycles>100000) $fatal(1,"result timeout byte=%0d",byte_index);
                end
                beat_index=byte_index/8;
                if (m_axis_tdata !== expected_data || m_axis_tkeep !== expected_keep ||
                    m_axis_tlast !== (byte_index+valid_bytes==bytes) || irq)
                    $fatal(1,"result mismatch beat=%0d got=%h keep=%h expected=%h keep=%h last=%b irq=%b",
                           beat_index,m_axis_tdata,m_axis_tkeep,expected_data,expected_keep,m_axis_tlast,irq);
                m_axis_tready=1; @(negedge clk_compute); m_axis_tready=0;
            end
            cycles=0;
            while (!irq) begin @(negedge clk_compute); cycles=cycles+1; if(cycles>1000) $fatal(1,"IRQ timeout"); end
            check_reg(REG_STATUS,STATUS_DONE); check_reg(REG_IRQ_STATUS,IRQ_DONE);
            check_reg(REG_ERROR_CODE,ERR_NONE); check_reg(REG_IN_BYTES_ACCEPTED,accepted_in);
            check_reg(REG_OUT_BYTES_ACCEPTED,bytes);
            write_reg(REG_IRQ_STATUS,IRQ_DONE); check_reg(REG_STATUS,0);
            if (irq) $fatal(1,"IRQ did not clear");
        end
    endtask

    task automatic check_invalid_projection_id;
        integer cycles;
        begin
            reset_core();
            write_reg(REG_BLOCK_ID,0); write_reg(REG_SHAPE_ID,1); write_reg(REG_WORK_ID,0);
            write_reg(REG_HOST_TAG,777); write_reg(REG_EXPECT_IN_BYTES,10248);
            write_reg(REG_EXPECT_OUT_BYTES,256); write_reg(REG_COMMAND,CMD_START);
            check_reg(REG_ACTIVE_TAG,777);
            cycles=0;
            while (!irq) begin
                @(negedge clk_compute); cycles=cycles+1;
                if (cycles>1000) $fatal(1,"invalid projection ID did not raise IRQ");
            end
            check_reg(REG_STATUS,STATUS_ERROR); check_reg(REG_ERROR_CODE,ERR_SELECTION);
            check_reg(REG_IN_BYTES_ACCEPTED,0); check_reg(REG_OUT_BYTES_ACCEPTED,0);
            write_reg(REG_IRQ_STATUS,IRQ_ERROR); check_reg(REG_STATUS,0);
        end
    endtask

    initial begin
        if (!$value$plusargs("packet=%s",packet_file) || !$value$plusargs("gold=%s",golden_file) ||
            !$value$plusargs("cases=%s",cases_file)) $fatal(1,"missing fixture plusarg");
        if (!$value$plusargs("max_block=%d",max_block_id)) max_block_id=37;
        $readmemh(packet_file,packet); $readmemh(golden_file,golden);
        cases_fd=$fopen(cases_file,"r"); if (!cases_fd) $fatal(1,"cannot open cases");
        reset_core(); check_reg(REG_CONFIG_ID,CONFIG_ID);
        while (!$feof(cases_fd)) begin
            scan_rc=$fscanf(cases_fd,"%d %d %d %d %d %d %d\n",
                            block_id,work_id,tag,in_offset,in_bytes,out_offset,out_bytes);
            if (scan_rc==7) begin
                if (block_id<1 || block_id>max_block_id || in_bytes<=0 || out_bytes<=0)
                    $fatal(1,"invalid fixture block or byte length");
                $display("CASE block=%0d work=%0d tag=%0d input=%0d output=%0d",block_id,work_id,tag,in_bytes,out_bytes);
                start_work(block_id,work_id,tag,in_bytes,out_bytes);
                send_packet(in_offset,in_bytes);
                receive_result(out_offset,out_bytes,in_bytes);
                case_count=case_count+1;
            end else if (scan_rc!=-1) $fatal(1,"malformed case record");
        end
        $fclose(cases_fd);
        check_invalid_projection_id();
        $display("PASS FFN batch M6/M7/M8 representative cases=%0d",case_count);
        $finish;
    end

    initial begin
        repeat (2000000) @(posedge clk_compute);
        $fatal(1,"watchdog");
    end
endmodule
