`include "pio_programs.vh"
`default_nettype none
// SPI -> UART: repeats a 4-byte SPI burst (command 9F, the flash "read ID"
// opcode, then three 00) and sends the three bytes read back out over UART.
// X2Y2: SCK, MOSI, MISO, CS_n, SCK = clk/8. X2Y1 pin 0: UART out, 8 clocks/bit.
module spi_to_uart (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] s_data;
    wire s_valid, s_last, u_ready;

    // step = SPI byte in progress. The engine pushes byte n before it pulls
    // word n+1, so holding tx_tvalid low while a result is draining is enough
    // to keep one counter for both directions.
    reg [1:0] step;
    reg [3:0] low;
    wire cmd = (step == 2'd0);
    wire s_ready = !s_last || cmd || u_ready;
    always @(posedge clk) begin
        if (!rst_n) begin
            low <= 4'd0;
            step <= 2'd0;
        end else begin
            if (s_valid && !s_last) low <= s_data;
            if (s_valid && s_last && s_ready) step <= step + 2'd1;
        end
    end

    pio_unit #(.LOC("X2Y2.A"), .PROG(`SPI_MODE0_PROG), .MAP(`SPI_MODE0_MAP)) u_spi (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({cmd, 2'b00, {5{cmd}}, step == 2'd3, 2'b00}), .tx_tvalid(!s_valid), .tx_tready(),
        .rx_tdata(s_data), .rx_tvalid(s_valid), .rx_tlast(s_last), .rx_tready(s_ready)
    );
    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_TX_PROG), .MAP(`UART_TX_MAP)) u_uart (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({3'b000, s_data, low}), .tx_tvalid(s_valid && s_last && !cmd), .tx_tready(u_ready),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {5'b0, s_valid, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
