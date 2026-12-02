`default_nettype none

// Synthetic Navigator board smoke. deployable=false.
// The expected table is generated from the independent scalar expression
// sum(q=0..2, A(row,q)*W(q,col)); it does not inspect DUT state.
module m8_w4_clock_board_smoke #(
    parameter bit W4_EXTRA_PIPELINE = 1'b0,
    parameter bit W4_TILE_PIPELINE = 1'b0
) (
    input  wire        clk_compute,
    input  wire        start,
    output wire        done,
    output wire        pass,
    output wire [31:0] signature
);
    localparam [31:0] TAG = 32'h84c25b38;
    localparam [3:0] REQ0=0, VEC0=1, VEC1=2, RSP0=3,
                     REQ1=4, VEC2=5, RESULTS=6, RSP1=7, FINISHED=8;
    reg [3:0] state;
    reg done_q, pass_q;
    reg [31:0] signature_q;
    reg [11:0] timeout_q;
    reg [9:0] result_index;
    reg [127:0] a_vector;
    reg [255:0] b_vector;
    integer lane;
    integer wtmp;

    wire tile_ready, mac_ready, result_valid, result_last, rsp_valid, rsp_last;
    wire [31:0] result_tag, rsp_tag;
    wire [15:0] result_row, result_col, rsp_slice, accepted_count, committed_count;
    wire signed [31:0] result_value;
    wire fault, quiescent;
    wire second_slice = (state == REQ1 || state == VEC2 || state == RESULTS || state == RSP1);
    wire tile_valid = (state == REQ0 || state == REQ1);
    wire mac_valid = (state == VEC0 || state == VEC1 || state == VEC2);
    wire [15:0] local_q = (state == VEC1) ? 16'd1 : 16'd0;

    function automatic integer act(input integer row, input integer q);
        integer v;
        begin
            v = (row * 37 + q * 83 + 11) % 256;
            act = v - 128;
        end
    endfunction

    function automatic integer weight(input integer q, input integer col);
        integer v;
        begin
            // Distinguish the two 16-column halves for every K vector.
            v = (col * 5 + q * 7 + 3 + (col / 16) * (2 * q + 1)) % 16;
            weight = v - 8;
        end
    endfunction

    function automatic [31:0] expected(input integer idx);
        begin
            case (idx)
                10'd0: expected = 32'sd174;
                10'd1: expected = -32'sd336;
                10'd2: expected = -32'sd302;
                10'd3: expected = 32'sd276;
                10'd4: expected = -32'sd234;
                10'd5: expected = -32'sd200;
                10'd6: expected = 32'sd1162;
                10'd7: expected = -32'sd132;
                10'd8: expected = -32'sd98;
                10'd9: expected = 32'sd1264;
                10'd10: expected = -32'sd30;
                10'd11: expected = 32'sd4;
                10'd12: expected = -32'sd506;
                10'd13: expected = 32'sd72;
                10'd14: expected = 32'sd106;
                10'd15: expected = -32'sd404;
                10'd16: expected = 32'sd200;
                10'd17: expected = 32'sd234;
                10'd18: expected = -32'sd1060;
                10'd19: expected = 32'sd302;
                10'd20: expected = 32'sd336;
                10'd21: expected = -32'sd174;
                10'd22: expected = 32'sd404;
                10'd23: expected = 32'sd438;
                10'd24: expected = -32'sd72;
                10'd25: expected = 32'sd506;
                10'd26: expected = -32'sd4;
                10'd27: expected = 32'sd30;
                10'd28: expected = 32'sd608;
                10'd29: expected = 32'sd98;
                10'd30: expected = 32'sd132;
                10'd31: expected = -32'sd1162;
                10'd32: expected = -32'sd196;
                10'd33: expected = -32'sd151;
                10'd34: expected = -32'sd154;
                10'd35: expected = -32'sd205;
                10'd36: expected = -32'sd160;
                10'd37: expected = -32'sd163;
                10'd38: expected = 32'sd1162;
                10'd39: expected = -32'sd169;
                10'd40: expected = -32'sd172;
                10'd41: expected = 32'sd1153;
                10'd42: expected = -32'sd178;
                10'd43: expected = -32'sd181;
                10'd44: expected = -32'sd136;
                10'd45: expected = -32'sd187;
                10'd46: expected = -32'sd190;
                10'd47: expected = -32'sd145;
                10'd48: expected = 32'sd163;
                10'd49: expected = 32'sd160;
                10'd50: expected = -32'sd1171;
                10'd51: expected = 32'sd154;
                10'd52: expected = 32'sd151;
                10'd53: expected = 32'sd196;
                10'd54: expected = 32'sd145;
                10'd55: expected = 32'sd142;
                10'd56: expected = 32'sd187;
                10'd57: expected = 32'sd136;
                10'd58: expected = 32'sd181;
                10'd59: expected = 32'sd178;
                10'd60: expected = 32'sd127;
                10'd61: expected = 32'sd172;
                10'd62: expected = 32'sd169;
                10'd63: expected = -32'sd1162;
                10'd64: expected = -32'sd566;
                10'd65: expected = 32'sd34;
                10'd66: expected = -32'sd6;
                10'd67: expected = -32'sd686;
                10'd68: expected = -32'sd86;
                10'd69: expected = -32'sd126;
                10'd70: expected = 32'sd1162;
                10'd71: expected = -32'sd206;
                10'd72: expected = -32'sd246;
                10'd73: expected = 32'sd1042;
                10'd74: expected = -32'sd326;
                10'd75: expected = -32'sd366;
                10'd76: expected = 32'sd234;
                10'd77: expected = -32'sd446;
                10'd78: expected = -32'sd486;
                10'd79: expected = 32'sd114;
                10'd80: expected = 32'sd126;
                10'd81: expected = 32'sd86;
                10'd82: expected = -32'sd1282;
                10'd83: expected = 32'sd6;
                10'd84: expected = -32'sd34;
                10'd85: expected = 32'sd566;
                10'd86: expected = -32'sd114;
                10'd87: expected = -32'sd154;
                10'd88: expected = 32'sd446;
                10'd89: expected = -32'sd234;
                10'd90: expected = 32'sd366;
                10'd91: expected = 32'sd326;
                10'd92: expected = -32'sd354;
                10'd93: expected = 32'sd246;
                10'd94: expected = 32'sd206;
                10'd95: expected = -32'sd1162;
                10'd96: expected = 32'sd856;
                10'd97: expected = 32'sd731;
                10'd98: expected = -32'sd626;
                10'd99: expected = 32'sd881;
                10'd100: expected = 32'sd756;
                10'd101: expected = -32'sd601;
                10'd102: expected = -32'sd630;
                10'd103: expected = 32'sd781;
                10'd104: expected = -32'sd576;
                10'd105: expected = -32'sd605;
                10'd106: expected = 32'sd806;
                10'd107: expected = -32'sd551;
                10'd108: expected = -32'sd676;
                10'd109: expected = 32'sd831;
                10'd110: expected = -32'sd526;
                10'd111: expected = -32'sd651;
                10'd112: expected = 32'sd601;
                10'd113: expected = -32'sd756;
                10'd114: expected = 32'sd655;
                10'd115: expected = 32'sd626;
                10'd116: expected = -32'sd731;
                10'd117: expected = -32'sd856;
                10'd118: expected = 32'sd651;
                10'd119: expected = -32'sd706;
                10'd120: expected = -32'sd831;
                10'd121: expected = 32'sd676;
                10'd122: expected = 32'sd551;
                10'd123: expected = -32'sd806;
                10'd124: expected = 32'sd701;
                10'd125: expected = 32'sd576;
                10'd126: expected = -32'sd781;
                10'd127: expected = 32'sd630;
                10'd128: expected = 32'sd486;
                10'd129: expected = 32'sd916;
                10'd130: expected = -32'sd478;
                10'd131: expected = 32'sd400;
                10'd132: expected = 32'sd830;
                10'd133: expected = -32'sd564;
                10'd134: expected = -32'sd630;
                10'd135: expected = 32'sd744;
                10'd136: expected = -32'sd650;
                10'd137: expected = -32'sd716;
                10'd138: expected = 32'sd658;
                10'd139: expected = -32'sd736;
                10'd140: expected = -32'sd306;
                10'd141: expected = 32'sd572;
                10'd142: expected = -32'sd822;
                10'd143: expected = -32'sd392;
                10'd144: expected = 32'sd564;
                10'd145: expected = -32'sd830;
                10'd146: expected = 32'sd544;
                10'd147: expected = 32'sd478;
                10'd148: expected = -32'sd916;
                10'd149: expected = -32'sd486;
                10'd150: expected = 32'sd392;
                10'd151: expected = -32'sd1002;
                10'd152: expected = -32'sd572;
                10'd153: expected = 32'sd306;
                10'd154: expected = 32'sd736;
                10'd155: expected = -32'sd658;
                10'd156: expected = 32'sd220;
                10'd157: expected = 32'sd650;
                10'd158: expected = -32'sd744;
                10'd159: expected = 32'sd630;
                10'd160: expected = -32'sd396;
                10'd161: expected = -32'sd691;
                10'd162: expected = 32'sd694;
                10'd163: expected = -32'sd337;
                10'd164: expected = -32'sd632;
                10'd165: expected = 32'sd753;
                10'd166: expected = -32'sd630;
                10'd167: expected = -32'sd573;
                10'd168: expected = 32'sd812;
                10'd169: expected = -32'sd571;
                10'd170: expected = -32'sd514;
                10'd171: expected = 32'sd871;
                10'd172: expected = 32'sd576;
                10'd173: expected = -32'sd455;
                10'd174: expected = 32'sd930;
                10'd175: expected = 32'sd635;
                10'd176: expected = -32'sd753;
                10'd177: expected = 32'sd632;
                10'd178: expected = 32'sd689;
                10'd179: expected = -32'sd694;
                10'd180: expected = 32'sd691;
                10'd181: expected = 32'sd396;
                10'd182: expected = -32'sd635;
                10'd183: expected = 32'sd750;
                10'd184: expected = 32'sd455;
                10'd185: expected = -32'sd576;
                10'd186: expected = -32'sd871;
                10'd187: expected = 32'sd514;
                10'd188: expected = -32'sd517;
                10'd189: expected = -32'sd812;
                10'd190: expected = 32'sd573;
                10'd191: expected = 32'sd630;
                10'd192: expected = -32'sd766;
                10'd193: expected = -32'sd506;
                10'd194: expected = 32'sd842;
                10'd195: expected = -32'sd818;
                10'd196: expected = -32'sd558;
                10'd197: expected = 32'sd790;
                10'd198: expected = -32'sd630;
                10'd199: expected = -32'sd610;
                10'd200: expected = 32'sd738;
                10'd201: expected = -32'sd682;
                10'd202: expected = -32'sd662;
                10'd203: expected = 32'sd686;
                10'd204: expected = 32'sd946;
                10'd205: expected = -32'sd714;
                10'd206: expected = 32'sd634;
                10'd207: expected = 32'sd894;
                10'd208: expected = -32'sd790;
                10'd209: expected = 32'sd558;
                10'd210: expected = 32'sd578;
                10'd211: expected = -32'sd842;
                10'd212: expected = 32'sd506;
                10'd213: expected = 32'sd766;
                10'd214: expected = -32'sd894;
                10'd215: expected = 32'sd454;
                10'd216: expected = 32'sd714;
                10'd217: expected = -32'sd946;
                10'd218: expected = -32'sd686;
                10'd219: expected = 32'sd662;
                10'd220: expected = -32'sd998;
                10'd221: expected = -32'sd738;
                10'd222: expected = 32'sd610;
                10'd223: expected = 32'sd630;
                10'd224: expected = 32'sd144;
                10'd225: expected = -32'sd321;
                10'd226: expected = -32'sd290;
                10'd227: expected = 32'sd237;
                10'd228: expected = -32'sd228;
                10'd229: expected = -32'sd197;
                10'd230: expected = 32'sd1162;
                10'd231: expected = -32'sd135;
                10'd232: expected = -32'sd104;
                10'd233: expected = 32'sd1255;
                10'd234: expected = -32'sd42;
                10'd235: expected = -32'sd11;
                10'd236: expected = -32'sd476;
                10'd237: expected = 32'sd51;
                10'd238: expected = 32'sd82;
                10'd239: expected = -32'sd383;
                10'd240: expected = 32'sd197;
                10'd241: expected = 32'sd228;
                10'd242: expected = -32'sd1069;
                10'd243: expected = 32'sd290;
                10'd244: expected = 32'sd321;
                10'd245: expected = -32'sd144;
                10'd246: expected = 32'sd383;
                10'd247: expected = 32'sd414;
                10'd248: expected = -32'sd51;
                10'd249: expected = 32'sd476;
                10'd250: expected = 32'sd11;
                10'd251: expected = 32'sd42;
                10'd252: expected = 32'sd569;
                10'd253: expected = 32'sd104;
                10'd254: expected = 32'sd135;
                10'd255: expected = -32'sd1162;
                10'd256: expected = -32'sd226;
                10'd257: expected = -32'sd136;
                10'd258: expected = -32'sd142;
                10'd259: expected = -32'sd244;
                10'd260: expected = -32'sd154;
                10'd261: expected = -32'sd160;
                10'd262: expected = 32'sd1162;
                10'd263: expected = -32'sd172;
                10'd264: expected = -32'sd178;
                10'd265: expected = 32'sd1144;
                10'd266: expected = -32'sd190;
                10'd267: expected = -32'sd196;
                10'd268: expected = -32'sd106;
                10'd269: expected = -32'sd208;
                10'd270: expected = -32'sd214;
                10'd271: expected = -32'sd124;
                10'd272: expected = 32'sd160;
                10'd273: expected = 32'sd154;
                10'd274: expected = -32'sd1180;
                10'd275: expected = 32'sd142;
                10'd276: expected = 32'sd136;
                10'd277: expected = 32'sd226;
                10'd278: expected = 32'sd124;
                10'd279: expected = 32'sd118;
                10'd280: expected = 32'sd208;
                10'd281: expected = 32'sd106;
                10'd282: expected = 32'sd196;
                10'd283: expected = 32'sd190;
                10'd284: expected = 32'sd88;
                10'd285: expected = 32'sd178;
                10'd286: expected = 32'sd172;
                10'd287: expected = -32'sd1162;
                10'd288: expected = -32'sd596;
                10'd289: expected = 32'sd49;
                10'd290: expected = 32'sd6;
                10'd291: expected = -32'sd725;
                10'd292: expected = -32'sd80;
                10'd293: expected = -32'sd123;
                10'd294: expected = 32'sd1162;
                10'd295: expected = -32'sd209;
                10'd296: expected = -32'sd252;
                10'd297: expected = 32'sd1033;
                10'd298: expected = -32'sd338;
                10'd299: expected = -32'sd381;
                10'd300: expected = 32'sd264;
                10'd301: expected = -32'sd467;
                10'd302: expected = -32'sd510;
                10'd303: expected = 32'sd135;
                10'd304: expected = 32'sd123;
                10'd305: expected = 32'sd80;
                10'd306: expected = -32'sd1291;
                10'd307: expected = -32'sd6;
                10'd308: expected = -32'sd49;
                10'd309: expected = 32'sd596;
                10'd310: expected = -32'sd135;
                10'd311: expected = -32'sd178;
                10'd312: expected = 32'sd467;
                10'd313: expected = -32'sd264;
                10'd314: expected = 32'sd381;
                10'd315: expected = 32'sd338;
                10'd316: expected = -32'sd393;
                10'd317: expected = 32'sd252;
                10'd318: expected = 32'sd209;
                10'd319: expected = -32'sd1162;
                10'd320: expected = 32'sd826;
                10'd321: expected = 32'sd746;
                10'd322: expected = -32'sd614;
                10'd323: expected = 32'sd842;
                10'd324: expected = 32'sd762;
                10'd325: expected = -32'sd598;
                10'd326: expected = -32'sd630;
                10'd327: expected = 32'sd778;
                10'd328: expected = -32'sd582;
                10'd329: expected = -32'sd614;
                10'd330: expected = 32'sd794;
                10'd331: expected = -32'sd566;
                10'd332: expected = -32'sd646;
                10'd333: expected = 32'sd810;
                10'd334: expected = -32'sd550;
                10'd335: expected = -32'sd630;
                10'd336: expected = 32'sd598;
                10'd337: expected = -32'sd762;
                10'd338: expected = 32'sd646;
                10'd339: expected = 32'sd614;
                10'd340: expected = -32'sd746;
                10'd341: expected = -32'sd826;
                10'd342: expected = 32'sd630;
                10'd343: expected = -32'sd730;
                10'd344: expected = -32'sd810;
                10'd345: expected = 32'sd646;
                10'd346: expected = 32'sd566;
                10'd347: expected = -32'sd794;
                10'd348: expected = 32'sd662;
                10'd349: expected = 32'sd582;
                10'd350: expected = -32'sd778;
                10'd351: expected = 32'sd630;
                10'd352: expected = 32'sd456;
                10'd353: expected = 32'sd931;
                10'd354: expected = -32'sd466;
                10'd355: expected = 32'sd361;
                10'd356: expected = 32'sd836;
                10'd357: expected = -32'sd561;
                10'd358: expected = -32'sd630;
                10'd359: expected = 32'sd741;
                10'd360: expected = -32'sd656;
                10'd361: expected = -32'sd725;
                10'd362: expected = 32'sd646;
                10'd363: expected = -32'sd751;
                10'd364: expected = -32'sd276;
                10'd365: expected = 32'sd551;
                10'd366: expected = -32'sd846;
                10'd367: expected = -32'sd371;
                10'd368: expected = 32'sd561;
                10'd369: expected = -32'sd836;
                10'd370: expected = 32'sd535;
                10'd371: expected = 32'sd466;
                10'd372: expected = -32'sd931;
                10'd373: expected = -32'sd456;
                10'd374: expected = 32'sd371;
                10'd375: expected = -32'sd1026;
                10'd376: expected = -32'sd551;
                10'd377: expected = 32'sd276;
                10'd378: expected = 32'sd751;
                10'd379: expected = -32'sd646;
                10'd380: expected = 32'sd181;
                10'd381: expected = 32'sd656;
                10'd382: expected = -32'sd741;
                10'd383: expected = 32'sd630;
                10'd384: expected = -32'sd426;
                10'd385: expected = -32'sd676;
                10'd386: expected = 32'sd706;
                10'd387: expected = -32'sd376;
                10'd388: expected = -32'sd626;
                10'd389: expected = 32'sd756;
                10'd390: expected = -32'sd630;
                10'd391: expected = -32'sd576;
                10'd392: expected = 32'sd806;
                10'd393: expected = -32'sd580;
                10'd394: expected = -32'sd526;
                10'd395: expected = 32'sd856;
                10'd396: expected = 32'sd606;
                10'd397: expected = -32'sd476;
                10'd398: expected = 32'sd906;
                10'd399: expected = 32'sd656;
                10'd400: expected = -32'sd756;
                10'd401: expected = 32'sd626;
                10'd402: expected = 32'sd680;
                10'd403: expected = -32'sd706;
                10'd404: expected = 32'sd676;
                10'd405: expected = 32'sd426;
                10'd406: expected = -32'sd656;
                10'd407: expected = 32'sd726;
                10'd408: expected = 32'sd476;
                10'd409: expected = -32'sd606;
                10'd410: expected = -32'sd856;
                10'd411: expected = 32'sd526;
                10'd412: expected = -32'sd556;
                10'd413: expected = -32'sd806;
                10'd414: expected = 32'sd576;
                10'd415: expected = 32'sd630;
                10'd416: expected = -32'sd796;
                10'd417: expected = -32'sd491;
                10'd418: expected = 32'sd854;
                10'd419: expected = -32'sd857;
                10'd420: expected = -32'sd552;
                10'd421: expected = 32'sd793;
                10'd422: expected = -32'sd630;
                10'd423: expected = -32'sd613;
                10'd424: expected = 32'sd732;
                10'd425: expected = -32'sd691;
                10'd426: expected = -32'sd674;
                10'd427: expected = 32'sd671;
                10'd428: expected = 32'sd976;
                10'd429: expected = -32'sd735;
                10'd430: expected = 32'sd610;
                10'd431: expected = 32'sd915;
                10'd432: expected = -32'sd793;
                10'd433: expected = 32'sd552;
                10'd434: expected = 32'sd569;
                10'd435: expected = -32'sd854;
                10'd436: expected = 32'sd491;
                10'd437: expected = 32'sd796;
                10'd438: expected = -32'sd915;
                10'd439: expected = 32'sd430;
                10'd440: expected = 32'sd735;
                10'd441: expected = -32'sd976;
                10'd442: expected = -32'sd671;
                10'd443: expected = 32'sd674;
                10'd444: expected = -32'sd1037;
                10'd445: expected = -32'sd732;
                10'd446: expected = 32'sd613;
                10'd447: expected = 32'sd630;
                10'd448: expected = 32'sd114;
                10'd449: expected = -32'sd306;
                10'd450: expected = -32'sd278;
                10'd451: expected = 32'sd198;
                10'd452: expected = -32'sd222;
                10'd453: expected = -32'sd194;
                10'd454: expected = 32'sd1162;
                10'd455: expected = -32'sd138;
                10'd456: expected = -32'sd110;
                10'd457: expected = 32'sd1246;
                10'd458: expected = -32'sd54;
                10'd459: expected = -32'sd26;
                10'd460: expected = -32'sd446;
                10'd461: expected = 32'sd30;
                10'd462: expected = 32'sd58;
                10'd463: expected = -32'sd362;
                10'd464: expected = 32'sd194;
                10'd465: expected = 32'sd222;
                10'd466: expected = -32'sd1078;
                10'd467: expected = 32'sd278;
                10'd468: expected = 32'sd306;
                10'd469: expected = -32'sd114;
                10'd470: expected = 32'sd362;
                10'd471: expected = 32'sd390;
                10'd472: expected = -32'sd30;
                10'd473: expected = 32'sd446;
                10'd474: expected = 32'sd26;
                10'd475: expected = 32'sd54;
                10'd476: expected = 32'sd530;
                10'd477: expected = 32'sd110;
                10'd478: expected = 32'sd138;
                10'd479: expected = -32'sd1162;
                10'd480: expected = -32'sd256;
                10'd481: expected = -32'sd121;
                10'd482: expected = -32'sd130;
                10'd483: expected = -32'sd283;
                10'd484: expected = -32'sd148;
                10'd485: expected = -32'sd157;
                10'd486: expected = 32'sd1162;
                10'd487: expected = -32'sd175;
                10'd488: expected = -32'sd184;
                10'd489: expected = 32'sd1135;
                10'd490: expected = -32'sd202;
                10'd491: expected = -32'sd211;
                10'd492: expected = -32'sd76;
                10'd493: expected = -32'sd229;
                10'd494: expected = -32'sd238;
                10'd495: expected = -32'sd103;
                10'd496: expected = 32'sd157;
                10'd497: expected = 32'sd148;
                10'd498: expected = -32'sd1189;
                10'd499: expected = 32'sd130;
                10'd500: expected = 32'sd121;
                10'd501: expected = 32'sd256;
                10'd502: expected = 32'sd103;
                10'd503: expected = 32'sd94;
                10'd504: expected = 32'sd229;
                10'd505: expected = 32'sd76;
                10'd506: expected = 32'sd211;
                10'd507: expected = 32'sd202;
                10'd508: expected = 32'sd49;
                10'd509: expected = 32'sd184;
                10'd510: expected = 32'sd175;
                10'd511: expected = -32'sd1162;
                default: expected = 32'd0;
            endcase
        end
    endfunction

    always @* begin
        a_vector = 128'd0;
        b_vector = 256'd0;
        for (lane=0; lane<16; lane=lane+1)
            a_vector[lane*8 +: 8] = (state == VEC0) ? act(lane,0) :
                                     (state == VEC1) ? act(lane,1) : act(lane,2);
        for (lane=0; lane<32; lane=lane+1) begin
            if (state == VEC0) wtmp = weight(0,lane);
            else if (state == VEC1) wtmp = weight(1,lane);
            else wtmp = weight(2,lane);
            b_vector[lane*8 +: 8] = {{4{wtmp[3]}}, wtmp[3:0]};
        end
    end

    assign done = done_q;
    assign pass = pass_q;
    assign signature = signature_q;

    compute_engine_top #(
        .M_ROWS(16), .N_COLS(32), .MAX_SLICE_K(64), .MAX_TOTAL_K(4096),
        .ACC_WIDTH(32), .DSP_ROWS(12), .MAC_PIPELINE(1'b1),
        .BROADCAST_OPERANDS(1'b1), .WEIGHT_MODE(2),
        .W4_EXTRA_PIPELINE(W4_EXTRA_PIPELINE),
        .W4_TILE_PIPELINE(W4_TILE_PIPELINE)
    ) dut (
        .clk_compute(clk_compute), .rst_compute(!start), .cancel(1'b0),
        .tile_req_valid(tile_valid), .tile_req_ready(tile_ready), .tile_req_tag(TAG),
        .tile_req_slice_id(second_slice ? 16'd1 : 16'd0),
        .tile_req_first_k(!second_slice), .tile_req_last_k(second_slice),
        .tile_req_m_valid(16'd16), .tile_req_n_valid(16'd32),
        .tile_req_k_valid(second_slice ? 16'd1 : 16'd2),
        .tile_req_k0(second_slice ? 32'd2 : 32'd0),
        .tile_req_batch(32'd5), .tile_req_m0(32'd17), .tile_req_n0(32'd29),
        .tile_req_arith_cfg(32'd0), .tile_req_a_signed(1'b1), .tile_req_b_signed(1'b1),
        .tile_req_za(8'd0), .tile_req_zb(8'd0),
        .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_tag(TAG),
        .mac_slice_id(second_slice ? 16'd1 : 16'd0), .mac_q(local_q),
        .mac_a(a_vector), .mac_b(b_vector),
        .result_valid(result_valid), .result_ready(state == RESULTS),
        .result_tag(result_tag), .result_row(result_row), .result_col(result_col),
        .result_value(result_value), .result_last(result_last),
        .slice_rsp_valid(rsp_valid), .slice_rsp_ready(state == RSP0 || state == RSP1),
        .slice_rsp_tag(rsp_tag), .slice_rsp_slice_id(rsp_slice), .slice_rsp_last_k(rsp_last),
        .fault(fault), .quiescent(quiescent),
        .accepted_count(accepted_count), .committed_count(committed_count)
    );

    always @(posedge clk_compute) begin
        if (!start) begin
            state <= REQ0; done_q <= 1'b0; pass_q <= 1'b0;
            signature_q <= 32'd0; timeout_q <= 12'd0; result_index <= 10'd0;
        end else if (!done_q) begin
            timeout_q <= timeout_q + 12'd1;
            if (fault || timeout_q == 12'd4095 ||
                (result_valid && state != RESULTS) ||
                (rsp_valid && state != RSP0 && state != RSP1) ||
                committed_count > accepted_count) begin
                done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d385745; state <= FINISHED;
            end else begin
                case (state)
                    REQ0: if (tile_ready) state <= VEC0;
                    VEC0: if (mac_ready) state <= VEC1;
                    VEC1: if (mac_ready) state <= RSP0;
                    RSP0: if (rsp_valid) begin
                        if (rsp_tag != TAG || rsp_slice != 16'd0 || rsp_last ||
                            accepted_count != 16'd2 || committed_count != 16'd2) begin
                            done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d385745; state <= FINISHED;
                        end else state <= REQ1;
                    end
                    REQ1: if (tile_ready) state <= VEC2;
                    VEC2: if (mac_ready) state <= RESULTS;
                    RESULTS: if (result_valid) begin
                        if (result_tag != TAG || result_row != (result_index / 32) ||
                            result_col != (result_index % 32) || result_last != (result_index == 10'd511) ||
                            result_value != expected(result_index) ||
                            accepted_count != 16'd1 || committed_count != 16'd1) begin
                            done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d385745; state <= FINISHED;
                        end else if (result_index == 10'd511) state <= RSP1;
                        else result_index <= result_index + 10'd1;
                    end
                    RSP1: if (rsp_valid) begin
                        done_q <= 1'b1; state <= FINISHED;
                        if (rsp_tag == TAG && rsp_slice == 16'd1 && rsp_last &&
                            accepted_count == 16'd1 && committed_count == 16'd1) begin
                            pass_q <= 1'b1; signature_q <= 32'h4d385734;
                        end else begin
                            pass_q <= 1'b0; signature_q <= 32'h4d385745;
                        end
                    end
                    default: begin done_q <= 1'b1; pass_q <= 1'b0; signature_q <= 32'h4d385745; end
                endcase
            end
        end
    end
endmodule
`default_nettype wire
