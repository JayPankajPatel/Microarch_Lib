`default_nettype none
// 256 x 16 bits, one access per clock: two of IHP's 256 x 8 memories side by side, always enabled:
// without A_WEN or A_REN they do nothing. The single 256 x 16 one is 119 um tall, too tall for the strip
// above the fabric. Self-test is off (A_BIST_EN), so the memory ignores its inputs. Each gets the signal of
// the pin beside it: constants would need 50 more cells and wires where the chip has no room for them. Their
// timing checks all refer to A_BIST_CLK, which stands still; they cost at most 0.07 mW per memory (ADR 0043).
module recorder_ram (
    input  wire        clk,
    input  wire [7:0]  addr,
    input  wire [15:0] wdata,
    input  wire        we, re,
    input  wire [3:0]  mask,  // which 4 bits to write, [3] is wdata[15:12]
    output wire [15:0] rdata
);
    RM_IHPSG13_1P_256x8_c3_bm_bist lo (
        .A_CLK(clk), .A_MEN(1'b1), .A_WEN(we), .A_REN(re), .A_ADDR(addr), .A_DIN(wdata[7:0]),
        .A_DLY(1'b1), .A_DOUT(rdata[7:0]), .A_BM({{4{mask[1]}}, {4{mask[0]}}}),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b1), .A_BIST_WEN(we),
        .A_BIST_REN(re), .A_BIST_ADDR(addr), .A_BIST_DIN(wdata[7:0]), .A_BIST_BM({{4{mask[1]}}, {4{mask[0]}}})
    );
    RM_IHPSG13_1P_256x8_c3_bm_bist hi (
        .A_CLK(clk), .A_MEN(1'b1), .A_WEN(we), .A_REN(re), .A_ADDR(addr), .A_DIN(wdata[15:8]),
        .A_DLY(1'b1), .A_DOUT(rdata[15:8]), .A_BM({{4{mask[3]}}, {4{mask[2]}}}),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b1), .A_BIST_WEN(we),
        .A_BIST_REN(re), .A_BIST_ADDR(addr), .A_BIST_DIN(wdata[15:8]), .A_BIST_BM({{4{mask[3]}}, {4{mask[2]}}})
    );
endmodule
`default_nettype wire
