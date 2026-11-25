`timescale 1ns/1ps
module tb_capture_pcm_trace;
    integer pcm_file;
    initial begin
        pcm_file=$fopen("axis_pcm32_words.hex", "w");
        if (!pcm_file) $fatal(1,"cannot create PCM trace");
    end
    logic src=0, clk=0, clock_on=1, rst_n=1;
    always #5 clk=~clk;
    always #7 if(clock_on) src=~src;
    logic lrck=1, sd=0;
    integer slot_edge=11;
    integer left_sample=0;
    always @(negedge src) begin
        if (slot_edge == 11) begin
            slot_edge=0;
            lrck=~lrck;
            if (!lrck) left_sample=left_sample+1;
        end else slot_edge=slot_edge+1;
        sd=(slot_edge>0 && slot_edge<=8) ? (((lrck ? 8'h5a : left_sample[7:0]) >> (8-slot_edge)) & 1) != 0 : 1'b1;
    end

    logic cfg=0, start=0, stop=0, clear_fault=0, cancel=0;
    logic armed=0, stopped=1, ready=1;
    logic req=0, rsp_ready=0, output_ready=1;
    logic [63:0] epoch=42, reqid=3;
    wire [2:0] state;
    wire [63:0] active_epoch, rspid, rsp_epoch;
    wire quiet, clean, fault, req_ready, rsp_valid, valid, last;
    wire signed [31:0] data;
    wire [3:0] keep, reason;
    wire [15:0] count, drops, gap;
    wire sat;
    audio_capture_top #(.SAMPLE_BITS(8),.SLOT_EDGES(12),.MSB_DELAY(1),
        .CHANNEL_LEVEL(0),.INDEX_BITS(16),.PERIOD_SAMPLES(5),.FIFO_DEPTH(16)) dut (
        .clk_sample(src),.clk_audio(clk),.rst_n(rst_n),.lrck(lrck),.sd(sd),
        .configure(cfg),.start(start),.stop(stop),.clear_fault(clear_fault),.cancel(cancel),
        .profile_valid(1'b1),.dma_armed(armed),.dma_stopped(stopped),.restart_ready(ready),
        .external_clock_error(1'b0),.requested_epoch(epoch),.state(state),.active_epoch(active_epoch),
        .source_stopped(quiet),.cleanup_done(clean),.fault_valid(fault),.first_fault(reason),
        .snapshot_req_valid(req),.snapshot_req_id(reqid),.snapshot_rsp_ready(rsp_ready),
        .snapshot_req_ready(req_ready),.snapshot_rsp_valid(rsp_valid),.snapshot_rsp_id(rspid),
        .snapshot_rsp_epoch(rsp_epoch),.snapshot_source_count(count),.snapshot_drop_count(drops),
        .snapshot_first_gap_index(gap),.snapshot_saturated(sat),
        .m_axis_tvalid(valid),.m_axis_tready(output_ready),.m_axis_tdata(data),.m_axis_tkeep(keep),.m_axis_tlast(last));

    integer received=0, previous;
    always @(posedge clk) if (rst_n && valid && output_ready) begin
        if (keep !== 4'hf || last !== (received%5==4)) $fatal(1,"packet boundary at beat %d",received);
        if (received!=0 && data !== previous+1) $fatal(1,"non-contiguous data observed=%0d prior=%0d",data,previous);
        if (active_epoch==42) $fdisplay(pcm_file, "%08x",data);
        previous=data;
        received=received+1;
    end

    task open_epoch;
        @(negedge clk); cfg=1;
        @(negedge clk); cfg=0;
        if (state != 1 || active_epoch != epoch) $fatal(1,"configure not accepted");
        start=1;
        @(negedge clk); start=0;
        if (state != 1) $fatal(1,"start accepted without armed DMA");
        armed=1; stopped=0;
        @(negedge clk); start=1;
        @(negedge clk); start=0;
        wait(state==3);
    endtask

    logic [31:0] held;
    initial begin
        #2 rst_n=0;
        #38 rst_n=1;
        wait(clean && quiet);
        open_epoch();
        wait(received==80);
        @(negedge clk); output_ready=0;
        wait(valid);
        @(negedge clk); held=data;

        // Start a snapshot with no sampling edges. Cancel must invalidate it
        // and keep the old response from satisfying another request later.
        @(negedge src); clock_on=0;
        @(negedge clk); req=1;
        if (!req_ready) $fatal(1,"snapshot unavailable before cancellation");
        @(negedge clk); req=0;
        repeat(8) @(negedge clk);
        if(rsp_valid) $fatal(1,"snapshot falsely completed with stopped clock");
        cancel=1;
        repeat(6) @(negedge clk);
        if(state!=4 || quiet || !valid || data!==held) $fatal(1,"invalid stop with no source clock");
        clock_on=1;
        wait(quiet);
        repeat(4) @(negedge clk);
        if (!valid || data!==held || rsp_valid) $fatal(1,"lost held beat or resurrected snapshot");
        armed=0; stopped=1;
        wait(state==0 && clean && quiet);
        @(negedge clk); cancel=0; epoch=43; received=0; output_ready=1;
        open_epoch();
        wait(received==5);
        @(negedge clk); reqid=4; req=1;
        @(negedge clk); req=0;
        wait(rsp_valid);
        if(rsp_epoch!=43 || rspid!=4 || count<5 || drops!=0 || sat || fault)
            $fatal(1,"new epoch snapshot mismatch");
        @(negedge clk); rsp_ready=1;
        $display("PASS: PCM trace through XPM and clock-loss recovery");
        $fclose(pcm_file);
        $finish;
    end
    initial begin #100000; $fatal(1,"overall timeout state=%0d clean=%0b received=%0d",state,clean,received); end
endmodule
