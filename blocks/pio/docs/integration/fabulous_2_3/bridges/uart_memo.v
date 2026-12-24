`include "pio_programs.vh"
`default_nettype none
// Keeps what a UART line says in the chip's memory and says it again on request. Load it with the
// memory given to the design (memory_settings() in blocks/pio/sw/snapshot.py, ADR 0043).
//
// X2Y1 pin 0: UART in, X2Y2 pin 0: UART out, 8N1, 115200 baud at 50 MHz. io_in[5] low: record from the
// start address on. High: send from there on, until it is low again. A host can also fill the memory
// before, then the chip sends that. In a byte the low 4 bits come first, as the PIO gives them.
module uart_memo #(
    parameter [11:0] DIV = 12'd53  // f_clk/(8*baud) - 1
) (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address, [5] send
    output wire [7:0] io_out,  // to the memory: [3:0] data, [4] write, [5] next, [7] rewind
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1], heard;
    wire heard_valid, tx_ready;

    reg [2:0] send;  // [1] is safe to use, [2] is one clock older
    reg [2:0] step;  // 0 low half, 4 high half and send; the others wait for the memory
    reg [3:0] low;
    reg next;        // a flip-flop: from the PIO's ready to the memory in one clock is too far for 50 MHz
    wire turn = send[1] != send[2];
    wire go = send[2] && step == 3'd4;
    always @(posedge clk)
        if (!rst_n) begin
            send <= 3'd0;
            step <= 3'd0;
            low  <= 4'd0;
            next <= 1'b0;
        end else begin
            send <= {send[1:0], io_in[5]};
            if (turn || !send[2]) step <= 3'd5;
            else if (step != 3'd4 || tx_ready) step <= step + 3'd1;
            next <= send[2] && !turn && (step == 3'd0 || (go && tx_ready));
            if (step == 3'd0) low <= q;
        end

    assign io_out = {turn, 1'b0, next, heard_valid && !send[2], heard};
    assign io_oeb = 8'b0000_0000;

    pio_unit #(.LOC("X2Y1.A"), .PROG(`UART_RX_PROG), .DIV(DIV), .MAP(`UART_RX_MAP)) u_rx (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(heard), .rx_tvalid(heard_valid), .rx_tlast(), .rx_tready(1'b1)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`UART_TX_PROG), .DIV(DIV), .MAP(`UART_TX_MAP)) u_tx (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({3'b000, q, low}), .tx_tvalid(go), .tx_tready(tx_ready),
        .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
endmodule
`default_nettype wire
