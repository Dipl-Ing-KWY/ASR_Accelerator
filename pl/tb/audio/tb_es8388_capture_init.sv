`timescale 1ns/1ps
module tb_es8388_capture_init #(parameter integer TOTAL=30000, TEST_MODE=0);
 reg clk=0, rst_n=0;
 always #5 clk=~clk;
 tri1 scl, sda;
 reg slave_sda_low=0, external_sda_low=0, external_scl_low=0;
 assign sda=(slave_sda_low || external_sda_low) ? 1'b0 : 1'bz;
 assign scl=external_scl_low ? 1'b0 : 1'bz;
 integer transaction=0, byte_index=0, bit_index=0, observed_stops=0;
 integer nack_transaction=-1, nack_byte=-1;
 reg active=0;
 reg [7:0] byte_acc=0;
 reg [15:0] seq_words[0:17];
 integer received_acks=0;
 initial begin
  seq_words[0]=16'h02f3; seq_words[1]=16'h04c0; seq_words[2]=16'h1936;
  seq_words[3]=16'h0884; seq_words[4]=16'h2bc0; seq_words[5]=16'h0005;
  seq_words[6]=16'h0140; seq_words[7]=16'h0300; seq_words[8]=16'h0944;
  seq_words[9]=16'h0af0; seq_words[10]=16'h0b02; seq_words[11]=16'h0c00;
  seq_words[12]=16'h0d02; seq_words[13]=16'h1802; seq_words[14]=16'h1000;
  seq_words[15]=16'h1100; seq_words[16]=16'h0f30; seq_words[17]=16'h0255;
 end
 function automatic [7:0] expected_byte(input integer trans,input integer pos);
   begin
     if(pos==0) expected_byte=8'h20;
     else if(pos==1) expected_byte=seq_words[trans][15:8];
     else expected_byte=seq_words[trans][7:0];
   end
 endfunction
 always @(negedge sda) if(rst_n && scl===1'b1 && !external_sda_low && !slave_sda_low) begin
   if(active) $fatal(1,"unexpected repeated START");
   if(transaction>=18) $fatal(1,"unexpected extra transaction");
   active=1; byte_index=0; bit_index=0; byte_acc=0;
 end
 always @(posedge scl) if(rst_n && active) begin
   if(bit_index<8) begin
     if(sda!==1'b0 && sda!==1'b1) $fatal(1,"unknown I2C data");
     byte_acc={byte_acc[6:0],sda};
     bit_index=bit_index+1;
     if(bit_index==8 && byte_acc!==expected_byte(transaction,byte_index))
       $fatal(1,"I2C data txn=%0d byte=%0d got=%h expected=%h",transaction,byte_index,byte_acc,expected_byte(transaction,byte_index));
   end else if(bit_index==8) begin
     if(transaction==nack_transaction && byte_index==nack_byte) begin
       if(sda!==1'b1) $fatal(1,"NACK line unexpectedly low");
     end else begin
       if(sda!==1'b0) $fatal(1,"ACK not asserted");
       received_acks=received_acks+1;
     end
     bit_index=9;
   end else $fatal(1,"unexpected clock inside I2C byte");
 end
 always @(negedge scl) if(rst_n && active) begin
   if(bit_index==8) slave_sda_low=!(transaction==nack_transaction && byte_index==nack_byte);
   else if(bit_index==9) begin slave_sda_low=0; byte_index=byte_index+1; bit_index=0; byte_acc=0; end
 end
 always @(posedge sda) if(rst_n && scl===1'b1 && active && !slave_sda_low) begin
   if(byte_index!=3 && !(transaction==nack_transaction && byte_index==nack_byte+1))
     $fatal(1,"early STOP txn=%0d bytes=%0d bits=%0d",transaction,byte_index,bit_index);
   active=0; observed_stops=observed_stops+1; transaction=transaction+1;
 end
 reg start_valid=0;
 wire start_ready,scl_drive_low,sda_drive_low,busy,done,ready,fault,stop_completed;
 wire [3:0] fault_code; wire [5:0] ack_count; wire [4:0] write_count,write_index;
 wire [1:0] byte_index_out; wire [31:0] last_write; wire [2:0] phase;
 assign scl=scl_drive_low ? 1'b0 : 1'bz;
 assign sda=sda_drive_low ? 1'b0 : 1'bz;
 es8388_capture_init #(.QUARTER_CYCLES(4),.SETTLE_CYCLES(23),
   .BUS_FREE_TIMEOUT_CYCLES(80),.SCL_HIGH_TIMEOUT_CYCLES(36),
   .STOP_TIMEOUT_CYCLES(60),.TOTAL_TIMEOUT_CYCLES(TOTAL)) dut (
   .clk(clk),.rst_n(rst_n),.start_valid(start_valid),.scl_in(scl),.sda_in(sda),
   .start_ready(start_ready),.scl_drive_low(scl_drive_low),.sda_drive_low(sda_drive_low),
   .busy(busy),.done(done),.ready(ready),.fault(fault),.stop_completed(stop_completed),
   .fault_code(fault_code),.ack_count(ack_count),.write_count(write_count),
   .write_index(write_index),.byte_index(byte_index_out),.last_write(last_write),.phase(phase));
 always @(posedge clk) begin
   if(rst_n && (scl_drive_low!==1'b0 && scl_drive_low!==1'b1 || sda_drive_low!==1'b0 && sda_drive_low!==1'b1))
     $fatal(1,"unknown open-drain drive control");
   if(rst_n && ready && (write_count!=18 || ack_count!=54 || transaction!=18))
     $fatal(1,"ready before 18 complete STOPs");
 end
 task reset_case;
   begin
     @(negedge clk); rst_n=0; start_valid=0; slave_sda_low=0; external_sda_low=0; external_scl_low=0;
     active=0; transaction=0; observed_stops=0; byte_index=0; bit_index=0; received_acks=0; byte_acc=0;
     repeat(4) @(negedge clk); rst_n=1; wait(start_ready);
   end
 endtask
 task launch;
   begin @(negedge clk); start_valid=1; @(negedge clk); start_valid=0; end
 endtask
 integer i,j,elapsed=0;
 always @(posedge clk) begin
   if(!rst_n) elapsed=0;
   else if(start_valid && start_ready) elapsed=0;
   else if(busy) elapsed=elapsed+1;

 end
 initial begin
   if(TEST_MODE!=0) begin
     reset_case();
     if(TEST_MODE==1) begin nack_transaction=0; nack_byte=0; end
     launch(); wait(done); #1;
     if(!fault || ready || fault_code!=(TEST_MODE==1 ? 1 : 5))
       $fatal(1,"deadline collision mode=%0d code=%0d elapsed=%0d",TEST_MODE,fault_code,elapsed);
     if(TEST_MODE==1 && (ack_count!=0 || write_count!=0 || !stop_completed))
       $fatal(1,"NACK/TOTAL failure accounting");
     if(TEST_MODE==2 && write_count!=0) $fatal(1,"STOP/TOTAL incorrectly committed write");
     if(TEST_MODE==3 && write_count!=18) $fatal(1,"settle/TOTAL lost completed writes");
     $display("PASS codec collision %0d",TEST_MODE); $finish;
   end
   reset_case(); launch(); @(negedge clk); start_valid=1;
   wait(write_count==1); @(negedge clk); $display("TIMING first stop %0d",elapsed);
   wait(phase==4); @(negedge clk); $display("TIMING settle entry %0d",elapsed);
   if(ready || done) $fatal(1,"settle ready too early");
   repeat(22) begin @(negedge clk); if(ready || done) $fatal(1,"settle shorter than 23 cycles"); end
   @(negedge clk); if(!ready || !done) $fatal(1,"settle did not finish after 23 cycles");
   wait(done); #1;
   if(!ready || fault || ack_count!=54 || write_count!=18 || observed_stops!=18 || received_acks!=54 || last_write!==32'h00110255)
     $fatal(1,"codec init mismatch: ack=%0d writes=%0d stop=%0d last=%h",ack_count,write_count,observed_stops,last_write);
   repeat(10) @(negedge clk);
   if(!ready || !done || start_ready || scl_drive_low || sda_drive_low) $fatal(1,"successful terminal not sticky/idle");
   $display("PASS codec sequence");
   $display("PASS codec settle");
   for(i=0;i<18;i=i+1) for(j=0;j<3;j=j+1) begin
     reset_case(); nack_transaction=i; nack_byte=j; launch(); wait(fault); if(i==0 && j==0) begin #1; $display("TIMING first NACK %0d",elapsed); end wait(done); #1;
     if(i==0 && j==0) $display("TIMING first NACK done %0d",elapsed);
     if(last_write !== (i==0 ? 32'b0 : (((i-1)<<16)|seq_words[i-1])))
       $fatal(1,"NACK last_write mismatch at %0d/%0d",i,j);
     if(!fault || fault_code!=1 || ready || write_count!=i || ack_count!=3*i+j || !stop_completed || observed_stops!=i+1)
       $fatal(1,"NACK %0d/%0d code=%0d ack=%0d write=%0d stops=%0d stopok=%b",i,j,fault_code,ack_count,write_count,observed_stops,stop_completed);
     repeat(2) @(negedge clk);
     if(start_ready || scl_drive_low || sda_drive_low) $fatal(1,"NACK terminal released incorrectly");
   end
   $display("PASS codec nacks");
   nack_transaction=-1; nack_byte=-1; reset_case(); external_sda_low=1; launch(); wait(done); #1;
   if(!fault || fault_code!=2 || ready || ack_count!=0 || write_count!=0 || scl_drive_low || sda_drive_low)
     $fatal(1,"bus busy timeout fault code=%0d",fault_code);
   reset_case(); launch();
   wait(active); @(negedge scl); external_scl_low=1;
   wait(done); #1;
   if(!fault || fault_code!=3 || ready || stop_completed || scl_drive_low || sda_drive_low)
     $fatal(1,"clock stretch timeout code=%0d stop=%b",fault_code,stop_completed);
   reset_case(); external_scl_low=1; launch(); wait(done); #1;
   if(!fault || fault_code!=2 || ready || ack_count!=0 || write_count!=0 || scl_drive_low || sda_drive_low)
     $fatal(1,"SCL bus busy timeout code=%0d",fault_code);
   reset_case(); launch(); wait(active); @(negedge scl); external_scl_low=1;
   repeat(15) @(negedge clk); external_scl_low=0;
   wait(done); #1;
   if(!ready || fault || write_count!=18 || ack_count!=54) $fatal(1,"finite SCL stretch failed");
   reset_case(); launch(); wait(phase==3); @(negedge clk); external_scl_low=1;
   wait(done); #1;
   if(!fault || fault_code!=4 || ready || stop_completed || write_count!=0 || scl_drive_low || sda_drive_low)
     $fatal(1,"STOP timeout code=%0d stop=%b writes=%0d",fault_code,stop_completed,write_count);
   reset_case(); nack_transaction=0; nack_byte=0; launch();
   wait(fault); @(negedge clk); external_scl_low=1;
   wait(done); #1;
   if(!fault || fault_code!=1 || ready || stop_completed || scl_drive_low || sda_drive_low)
     $fatal(1,"first NACK overwritten by STOP failure code=%0d",fault_code);
   $display("PASS codec busy timeout");
   nack_transaction=-1; nack_byte=-1; reset_case(); external_sda_low=1; launch();
   repeat(8) @(negedge clk);
   external_sda_low=0; repeat(4) @(negedge clk); external_sda_low=1;
   repeat(15) @(negedge clk);
   if(done || fault || transaction || scl_drive_low || sda_drive_low)
     $fatal(1,"short idle-high pulse permitted START");
   repeat(1) @(negedge clk);
   if(done || fault || transaction || ready) $fatal(1,"transient bus busy should wait");
   external_sda_low=0; wait(done); #1;
   if(!ready || fault || write_count!=18 || ack_count!=54) $fatal(1,"reset retry failed");
   reset_case(); launch();
   wait(observed_stops==1); #1; external_sda_low=1;
   repeat(3) @(negedge clk);
   if(write_count!=0 || stop_completed) $fatal(1,"STOP accepted unstable bus");
   external_sda_low=0;
   wait(done); #1;
   if(!ready || fault || write_count!=18 || ack_count!=54) $fatal(1,"STOP bus stability recovery failed");
   // Reset while a bit, ACK, STOP and settle are in flight. Release is asynchronous.
   reset_case(); launch(); wait(active && bit_index==4); #1; rst_n=0; #1;
   if(scl_drive_low || sda_drive_low || ready || fault || done) $fatal(1,"reset bit release");
   reset_case(); launch(); wait(active && bit_index==8); #1; rst_n=0; #1;
   if(scl_drive_low || sda_drive_low || ready || fault || done) $fatal(1,"reset ACK release");
   reset_case(); launch(); wait(phase==3); #1; rst_n=0; #1;
   if(scl_drive_low || sda_drive_low || ready || fault || done) $fatal(1,"reset STOP release");
   reset_case(); launch(); wait(phase==4); #1; rst_n=0; #1;
   if(scl_drive_low || sda_drive_low || ready || fault || done) $fatal(1,"reset settle release");
   reset_case(); launch(); wait(done); #1;
   if(!ready || fault || write_count!=18 || ack_count!=54) $fatal(1,"retry after in-flight resets");
   $display("PASS codec recovery");
   $display("PASS codec ALL"); $finish;
 end
 initial begin #30000000; $fatal(1,"overall timeout"); end
endmodule

module tb_codec_total #(parameter integer BUS_TIMEOUT=60, parameter integer EXPECTED=5);
 reg clk=0,rst_n=0,start=0;
 always #5 clk=~clk;
 wire start_ready,scl_low,sda_low,busy,done,ready,fault,stop_completed;
 wire [3:0] code; wire [5:0] ack; wire [4:0] writes,wi; wire [1:0] bi;
 wire [31:0] last_write; wire [2:0] phase;
 es8388_capture_init #(.QUARTER_CYCLES(4),.SETTLE_CYCLES(23),
  .BUS_FREE_TIMEOUT_CYCLES(BUS_TIMEOUT),.SCL_HIGH_TIMEOUT_CYCLES(36),
  .STOP_TIMEOUT_CYCLES(60),.TOTAL_TIMEOUT_CYCLES(12)) dut(
  .clk(clk),.rst_n(rst_n),.start_valid(start),.scl_in(1'b1),.sda_in(1'b0),
  .start_ready(start_ready),.scl_drive_low(scl_low),.sda_drive_low(sda_low),
  .busy(busy),.done(done),.ready(ready),.fault(fault),.stop_completed(stop_completed),
  .fault_code(code),.ack_count(ack),.write_count(writes),.write_index(wi),
  .byte_index(bi),.last_write(last_write),.phase(phase));
 initial begin
   #40; rst_n=1; wait(start_ready); @(negedge clk); start=1; @(negedge clk); start=0;
   wait(done); #1;
   if(!fault || code!=EXPECTED || ready || ack!=0 || writes!=0 || stop_completed || scl_low || sda_low)
     $fatal(1,"total/local deadline precedence code=%0d expected=%0d",code,EXPECTED);
   $display("PASS codec deadline %0d",EXPECTED); $finish;
 end
 initial begin #10000; $fatal(1,"deadline timeout"); end
endmodule
