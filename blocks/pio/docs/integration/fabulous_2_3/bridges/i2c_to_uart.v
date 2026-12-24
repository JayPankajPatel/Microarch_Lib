`include "pio_programs.vh"
`default_nettype none
// I2C -> UART: repeats a register read of register FE at address 50 (START,
// A0, FE, repeated START, A1, one byte with NACK, STOP) and sends the byte out
// over UART. io_out[2] is high while the target NACKs its address or FE.
// X2Y2: SDA, SCL, about 360 kHz at 50 MHz. X2Y1 pin 0: UART out, 115200 baud.
module i2c_to_uart (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [1] en
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] i_data;
    wire i_valid, i_last, u_ready;

    // step = I2C word in progress, as in spi_to_uart. Register FE makes every
    // word bit a constant or a step bit, which is what fits this in 16 LUTs.
    //   word        0: A0      1: FE       2: A1      3: FF (read)
    //   ack slot    release    release     release    release = NACK
    //   end / Sr    -          end, Sr     -          end, STOP
    reg [1:0] step;
    reg [3:0] hi, lo;  // the 9-bit result {byte, ack} arrives in 3 beats, low first
    reg nack;
    // All results, sent on or not, drain when the UART engine can take a byte.
    // The I2C engine waits meanwhile with SCL low.
    wire take = i_valid && u_ready;
    // done = i_valid && i_last && u_ready. Instantiated so abc9 shares it: left
    // to itself it duplicates the logic for speed and needs 17 LUTs.
    wire done;
    (* keep *) LUT3 #(.INIT(8'h80)) u_done (.I0(i_valid), .I1(i_last), .I2(u_ready), .O(done));
    always @(posedge clk) begin
        if (!rst_n) begin
            {hi, lo} <= 8'd0;
            step <= 2'd0;
            nack <= 1'b0;
        end else begin
            if (take) {hi, lo} <= {i_data, hi};
            if (done) step <= step + 2'd1;
            if (done && !step[1]) nack <= lo[0];
        end
    end

    wire [7:0] b = {1'b1, step[0], 1'b1, {4{step[0]}}, step[1]};
    pio_unit #(.LOC("X2Y2.A"), .PROG(`I2C_MASTER_PROG), .DIV(12'd13), .MAP(`I2C_MASTER_MAP)) u_i2c (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({b, 1'b1, step[0], !step[1]}), .tx_tvalid(!i_valid), .tx_tready(),
        .rx_tdata(i_data), .rx_tvalid(i_valid), .rx_tlast(i_last), .rx_tready(u_ready)
    );
    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_TX_PROG), .DIV(12'd53), .MAP(`UART_TX_MAP)) u_uart (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({3'b000, i_data[0], hi, lo[3:1]}), .tx_tvalid(i_valid && i_last && (&step)),
        .tx_tready(u_ready),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {5'b0, nack, 2'b0};
    assign io_oeb = 8'b1111_0011;
endmodule
`default_nettype wire
