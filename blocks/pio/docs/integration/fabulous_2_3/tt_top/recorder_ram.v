`default_nettype none
// 256 x 16 bits, one access per clock: two of IHP's 256 x 8 memories side by side, self-test
// ports tied off, and always enabled: without A_WEN or A_REN they do nothing. The single 256 x 16 one is 119 um tall, too tall for the strip above the fabric.
module recorder_ram (
    input  wire        clk,
    input  wire [7:0]  addr,
    input  wire [15:0] wdata,
    input  wire        we, re,
    output wire [15:0] rdata
);
    RM_IHPSG13_1P_256x8_c3_bm_bist lo (
        .A_CLK(clk), .A_MEN(1'b1), .A_WEN(we), .A_REN(re), .A_ADDR(addr), .A_DIN(wdata[7:0]),
        .A_DLY(1'b1), .A_DOUT(rdata[7:0]), .A_BM(8'hFF),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
        .A_BIST_REN(1'b0), .A_BIST_ADDR(8'h00), .A_BIST_DIN(8'h00), .A_BIST_BM(8'h00)
    );
    RM_IHPSG13_1P_256x8_c3_bm_bist hi (
        .A_CLK(clk), .A_MEN(1'b1), .A_WEN(we), .A_REN(re), .A_ADDR(addr), .A_DIN(wdata[15:8]),
        .A_DLY(1'b1), .A_DOUT(rdata[15:8]), .A_BM(8'hFF),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
        .A_BIST_REN(1'b0), .A_BIST_ADDR(8'h00), .A_BIST_DIN(8'h00), .A_BIST_BM(8'h00)
    );
endmodule
`default_nettype wire
