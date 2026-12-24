`include "pio_programs.vh"
`default_nettype none
// Records what a UART line carries: the PIO receives the bytes, the chip's recorder keeps them.
// It only listens. Load it with the recorder in fabric mode (settings(fabric=True) in
// blocks/pio/sw/snapshot.py).
//
// X2Y1 pin 0: the line, 8N1. Pads out: the recorder's data (3:0), strobe (4) and trigger (5),
// which rises with the first byte. The low half of a byte comes first.
module uart_listener #(
    parameter [11:0] DIV = 12'd53  // f_clk/(8*baud) - 1: 115200 baud at 50 MHz
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire [3:0] data;
    wire valid;
    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_RX_PROG), .DIV(DIV), .MAP(`UART_RX_MAP)) u_uart (
        .clk(clk), .rst_n(io_in[0]), .en(io_in[1]), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(data), .rx_tvalid(valid), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {2'b0, valid, valid, data};
    assign io_oeb = 8'b1100_0000;
endmodule
`default_nettype wire
