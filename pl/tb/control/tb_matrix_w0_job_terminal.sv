`timescale 1ns/1ps
module tb_matrix_w0_job_terminal;
    bit clk,rstn,start,cancel,ack,input_retired,c_retired,path_fault;
    bit [63:0] generation;
    wire launch,stop,irq,done,offline;
    wire [63:0] active_generation;
    matrix_w0_job_terminal dut(.*);
    always #5 clk=!clk;
    task tick; @(negedge clk);endtask
    initial begin
        tick;rstn=1;start=1;generation=41;tick;
        if(!launch || irq || active_generation!=41) $fatal;
        generation=42;tick;start=0;input_retired=1;tick;input_retired=0;
        if(irq || done || launch || active_generation!=41) $fatal;
        repeat(4) tick;
        c_retired=1;tick;c_retired=0;
        if(!irq || !done || offline) $fatal;
        ack=1;tick;ack=0;
        if(irq || done) $fatal;
        start=1;tick;start=0;
        if(!launch || active_generation!=42) $fatal;
        input_retired=1;cancel=1;tick;cancel=0;input_retired=0;
        if(!irq || !offline || done || !stop) $fatal;
        ack=1;c_retired=1;start=1;generation=43;repeat(4) tick;
        if(launch || done || !offline || irq || active_generation!=42) $fatal;
        $display("W0 terminal: delayed private C blocks IRQ; cancelled job stays isolated after ACK/late retire");
        $finish;
    end
endmodule
