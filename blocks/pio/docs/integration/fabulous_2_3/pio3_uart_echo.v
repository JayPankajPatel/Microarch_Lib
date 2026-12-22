`default_nettype none
// UART echo on two PIO tiles: X2Y2 receives (uart_rx.pio), a few LUTs join the
// two RX nibbles into a byte, X2Y1 sends it back (uart_tx.pio). 8 clocks/bit.
// Pads: io_in[0] rst_n, io_in[1] en, io_out[2] rx_tvalid, io_out[3] tx_tready.
module pio3_uart_echo (
    input  wire       clk,
    input  wire [7:0] io_in,
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] rx_tdata;
    wire rx_tvalid, rx_tlast, tx_tready;

    // Low nibble arrives first; the last beat carries the high nibble and is
    // held in the RX engine until the TX engine takes the whole byte.
    reg [3:0] low;
    always @(posedge clk) if (rx_tvalid && !rx_tlast) low <= rx_tdata;
    wire tx_tvalid = rx_tvalid && rx_tlast;
    wire rx_tready = !rx_tlast || tx_tready;

    (* keep, BEL="X2Y2.A" *) pio_bel #(
        .PROG(192'h000000000000000000000000000a10024580e409e7200220),
        .DIV (12'h000), .MAP (16'h3000)
    ) u_rx (
        .rst_n(rst_n), .en(en), .CLK(clk),
        .tx_tdata0(1'b0), .tx_tdata1(1'b0), .tx_tdata2(1'b0), .tx_tdata3(1'b0),
        .tx_tdata4(1'b0), .tx_tdata5(1'b0), .tx_tdata6(1'b0), .tx_tdata7(1'b0),
        .tx_tdata8(1'b0), .tx_tdata9(1'b0), .tx_tdata10(1'b0), .tx_tvalid(1'b0),
        .rx_tready(rx_tready), .rx_tvalid(rx_tvalid), .rx_tlast(rx_tlast),
        .rx_tdata0(rx_tdata[0]), .rx_tdata1(rx_tdata[1]),
        .rx_tdata2(rx_tdata[2]), .rx_tdata3(rx_tdata[3])
    );
    (* keep, BEL="X2Y1.A" *) pio_bel #(
        .PROG(192'h0000000000000000000000029c10257809c0827a30811801),
        .DIV (12'h000), .MAP (16'h3000)
    ) u_tx (
        .rst_n(rst_n), .en(en), .CLK(clk),
        .tx_tdata0(low[0]), .tx_tdata1(low[1]), .tx_tdata2(low[2]), .tx_tdata3(low[3]),
        .tx_tdata4(rx_tdata[0]), .tx_tdata5(rx_tdata[1]),
        .tx_tdata6(rx_tdata[2]), .tx_tdata7(rx_tdata[3]),
        .tx_tdata8(1'b0), .tx_tdata9(1'b0), .tx_tdata10(1'b0),
        .tx_tvalid(tx_tvalid), .tx_tready(tx_tready), .rx_tready(1'b0)
    );
    assign io_out = {4'b0, tx_tready, rx_tvalid, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
