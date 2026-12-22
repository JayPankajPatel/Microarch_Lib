`default_nettype none
// One PIO tile with vector ports, so the bridges do not repeat the BEL's
// bit-blasted port list. LOC picks the tile.
module pio_unit #(
    parameter LOC = "X2Y1.A",
    parameter [191:0] PROG = 0,
    parameter [11:0] DIV = 0,
    parameter [15:0] MAP = 0
) (
    input  wire        clk, rst_n, en,
    input  wire [10:0] tx_tdata,
    input  wire        tx_tvalid,
    output wire        tx_tready,
    output wire [3:0]  rx_tdata,
    output wire        rx_tvalid, rx_tlast,
    input  wire        rx_tready
);
    (* keep, BEL=LOC *) pio_bel #(.PROG(PROG), .DIV(DIV), .MAP(MAP)) u (
        .CLK(clk), .rst_n(rst_n), .en(en),
        .tx_tdata0(tx_tdata[0]), .tx_tdata1(tx_tdata[1]), .tx_tdata2(tx_tdata[2]),
        .tx_tdata3(tx_tdata[3]), .tx_tdata4(tx_tdata[4]), .tx_tdata5(tx_tdata[5]),
        .tx_tdata6(tx_tdata[6]), .tx_tdata7(tx_tdata[7]), .tx_tdata8(tx_tdata[8]),
        .tx_tdata9(tx_tdata[9]), .tx_tdata10(tx_tdata[10]),
        .tx_tvalid(tx_tvalid), .tx_tready(tx_tready),
        .rx_tdata0(rx_tdata[0]), .rx_tdata1(rx_tdata[1]),
        .rx_tdata2(rx_tdata[2]), .rx_tdata3(rx_tdata[3]),
        .rx_tvalid(rx_tvalid), .rx_tlast(rx_tlast), .rx_tready(rx_tready)
    );
endmodule
`default_nettype wire
