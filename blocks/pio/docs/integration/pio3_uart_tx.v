`default_nettype none
// Scratch integration check: Microarch_Lib pio_core as BEL PIO_SEQ3, running
// blocks/pio/sw/programs/uart_tx.pio (pio_asm output below), TX word 0x2A5.
module pio3_uart_tx (
    input  wire       clk,
    input  wire [7:0] io_in,
    output wire [7:0] io_out,
    output wire [7:0] io_oeb
);
    wire tx_tready;
    (* keep, BEL="X2Y1.A" *) pio_bel #(
        .PROG(192'h0000000000000000000000029c10257809c0827a30811801),
        .DIV (12'h000),
        .MAP (16'h3000)
    ) u_pio (
        .rst_n(io_in[0]), .en(io_in[1]),
        .tx_tdata0(1'b1), .tx_tdata1(1'b0), .tx_tdata2(1'b1), .tx_tdata3(1'b0),
        .tx_tdata4(1'b0), .tx_tdata5(1'b1), .tx_tdata6(1'b0), .tx_tdata7(1'b1),
        .tx_tdata8(1'b0), .tx_tdata9(1'b1), .tx_tdata10(1'b0),
        .tx_tvalid(io_in[2]), .rx_tready(1'b1),
        .tx_tready(tx_tready),
        .rx_tdata0(), .rx_tdata1(), .rx_tdata2(), .rx_tdata3(),
        .rx_tvalid(), .rx_tlast(), .irq(), .dummy_carry_out(),
        .pin_out0(), .pin_out1(), .pin_out2(), .pin_out3(),
        .pin_oe0(), .pin_oe1(), .pin_oe2(), .pin_oe3(),
        .CLK(clk)
    );
    assign io_out = {4'b0, tx_tready, 3'b0};
    assign io_oeb = 8'b1111_0111;  // io[2:0] in, io[3] out
endmodule
`default_nettype wire
