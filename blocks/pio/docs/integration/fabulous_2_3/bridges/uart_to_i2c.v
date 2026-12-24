`include "pio_programs.vh"
`default_nettype none
// UART -> I2C: every received byte is written to the target at address 50:
// START, A0, byte, STOP. X2Y1 pin 0: UART in, 115200 baud at 50 MHz.
// X2Y2: SDA, SCL, about 360 kHz at 50 MHz. A NACK is not reported.
module uart_to_i2c (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] u_data;
    wire u_valid, u_last, i_ready, i_rx_valid, i_rx_last;

    reg data_step;  // 0: address word, 1: data word
    reg [3:0] low;
    always @(posedge clk) begin
        if (!rst_n) begin
            low <= 4'd0;
            data_step <= 1'b0;
        end else begin
            if (u_valid && !u_last) low <= u_data;
            if (i_rx_valid && i_rx_last) data_step <= !data_step;
        end
    end
    // Word: byte, ack slot (1 = release), end flag, 0 = STOP.
    wire [7:0] b = data_step ? {u_data, low} : 8'hA0;
    wire i_valid = u_valid && u_last && !i_rx_valid;

    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_RX_PROG), .DIV(12'd53), .MAP(`UART_RX_MAP)) u_uart (
        .clk(clk), .rst_n(rst_n), .en(en), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(u_data), .rx_tvalid(u_valid), .rx_tlast(u_last),
        .rx_tready(!u_last || (data_step && i_ready && !i_rx_valid))
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`I2C_MASTER_PROG), .DIV(12'd13), .MAP(`I2C_MASTER_MAP)) u_i2c (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({b, 1'b1, data_step, 1'b0}), .tx_tvalid(i_valid), .tx_tready(i_ready),
        .rx_tdata(), .rx_tvalid(i_rx_valid), .rx_tlast(i_rx_last), .rx_tready(1'b1)
    );
    assign io_out = {5'b0, i_rx_valid, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
