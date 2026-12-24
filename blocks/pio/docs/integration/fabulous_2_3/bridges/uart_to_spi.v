`include "pio_programs.vh"
`default_nettype none
// UART -> SPI: every received byte is written as one single-byte SPI burst.
// X2Y1 pin 0: UART in, 8 clocks/bit. X2Y2: SCK, MOSI, MISO, CS_n, SCK = clk/8.
// MISO is ignored.
module uart_to_spi (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] u_data;
    wire u_valid, u_last, s_ready, s_rx_valid;

    // Low nibble first; the last beat (high nibble) stays in the UART engine
    // until the SPI engine takes the whole byte.
    reg [3:0] low;
    always @(posedge clk)
        if (!rst_n) low <= 4'd0;
        else if (u_valid && !u_last) low <= u_data;

    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_RX_PROG), .MAP(`UART_RX_MAP)) u_uart (
        .clk(clk), .rst_n(rst_n), .en(en), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(u_data), .rx_tvalid(u_valid), .rx_tlast(u_last), .rx_tready(!u_last || s_ready)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`SPI_MODE0_PROG), .MAP(`SPI_MODE0_MAP)) u_spi (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({u_data, low, 1'b1, 2'b00}), .tx_tvalid(u_valid && u_last), .tx_tready(s_ready),
        .rx_tdata(), .rx_tvalid(s_rx_valid), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {5'b0, s_rx_valid, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
