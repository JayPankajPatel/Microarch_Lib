`include "pio_programs.vh"
`default_nettype none
// I2C -> SPI, for PIO_IO fabrics (8 general pads): repeats a register read at
// I2C address 50 and writes each byte read out as one SPI burst.
//   X2Y2: SDA, SCL, about 360 kHz at 50 MHz.  X2Y1: SCK, MOSI, MISO, CS_n, clk/8.
//   in  [0] rst_n, [1] en, [3:2] register: 28 to 2B
//   out [4] a target NACK was seen (stays high), [6] LSB of the last byte written,
//       [7] toggles per byte written
// If the target NACKs, the byte is dropped and the read is retried.
module i2c_to_spi (
    input  wire       clk,
    input  wire [7:0] io_in,
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0], en = io_in[1];
    wire [3:0] i_data;
    wire i_valid, i_last, s_ready;

    //   word        0: A0      1: reg      2: A1      3: FF (read)
    //   ack slot    release    release     release    release = NACK
    //   end / Sr    -          end, Sr     -          end, STOP
    reg [1:0] step;
    reg [3:0] hi, lo;  // the 9-bit result {byte, ack} arrives in 3 beats, low first
    reg msb, full;     // a whole byte waits for the SPI engine
    reg bad;           // a byte of this transaction was NACKed
    reg nack, lsb, count;
    wire rd = &step;
    // Registered, so neither engine's ready reaches the other in the same clock.
    wire i_ready = !full;
    wire beat = i_valid && i_ready;
    always @(posedge clk) begin
        if (!rst_n) begin
            {hi, lo} <= 8'd0;
            msb <= 1'b0;
            lsb <= 1'b0;
            step <= 2'd0;
            full <= 1'b0;
            bad <= 1'b0;
            nack <= 1'b0;
            count <= 1'b0;
        end else begin
            if (beat && !i_last) {hi, lo} <= {i_data, hi};
            if (beat) msb <= i_data[0];
            if (full) lsb <= lo[1];
            if (beat && i_last) begin
                step <= step + 2'd1;
                bad <= !rd && (bad || lo[0]);
                if (!rd && lo[0]) nack <= 1'b1;
                if (rd && !bad) full <= 1'b1;
            end
            if (full && s_ready) begin
                full <= 1'b0;
                count <= !count;
            end
        end
    end

    reg [7:0] b;
    always @*
        case (step)
            2'd0: b = 8'hA0;
            2'd1: b = {6'b001010, io_in[3:2]};
            2'd2: b = 8'hA1;
            default: b = 8'hFF;
        endcase
    pio_unit #(.LOC("X2Y2.A"), .PROG(`I2C_MASTER_PROG), .DIV(12'd13), .MAP(`I2C_MASTER_MAP)) u_i2c (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({b, 1'b1, step[0], step == 2'd1}), .tx_tvalid(!i_valid), .tx_tready(),
        .rx_tdata(i_data), .rx_tvalid(i_valid), .rx_tlast(i_last), .rx_tready(i_ready)
    );
    pio_unit #(.LOC("X2Y1.A"), .PROG(`SPI_MODE0_PROG), .MAP(`SPI_MODE0_MAP)) u_spi (
        .clk(clk), .rst_n(rst_n), .en(en),
        .tx_tdata({msb, hi, lo[3:1], 1'b1, 2'b00}), .tx_tvalid(full), .tx_tready(s_ready),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {count, lsb, 1'b0, nack, 4'b0};
    assign io_oeb = 8'b0010_1111;
endmodule
`default_nettype wire
