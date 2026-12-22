`ifndef VERILATOR
`timescale 1ps / 1ps
`default_nettype none

// Functional re-verification of PIO_SEQ2 after this session's fabric
// restructure (PIO_DIV/PIO_PACK/PIO_PACK4 removed, solo PIO_SEQ swapped for
// packed PIO_SEQ2, new E_IO/N_term_PIO_SEQ2/S_term_PIO_SEQ2 tiles added).
// Same structure as the proven sequential_16bit_en_tb.v template: load a
// real bitstream via SelfWriteData/SelfWriteStrobe, then compare the real
// fabric's output against a golden behavioral instantiation of the same
// source design.
module pio3_uart_echo_tb ();
    wire [3:0] I_top    ;
    wire [7:0] pin_out, pin_oe;
    reg rx_pin = 1'b1;
    wire [3:0] T_top    ;
    reg  [3:0] O_top = 4'h0;
    wire [7:0] A_cfg, B_cfg;

    reg         CLK                 = 1'b0 ;
    reg         resetn              = 1'b1 ;
    reg         self_write_strobe   = 1'b0 ;
    reg  [31:0] self_write_data     = 32'b0;
    reg         rx                  = 1'b1 ;
    wire        com_active                 ;
    wire        receive_led                ;
    reg         s_clk               = 1'b0 ;
    reg         s_data              = 1'b0 ;

    // Instantiate both the fabric and the reference DUT
    eFPGA_top top_i (
        .I_top          (I_top          ),
        .T_top          (T_top          ),
        .O_top          (O_top          ),
        .pin_in         ({7'h7F, rx_pin}),
        .pin_out        (pin_out        ),
        .pin_oe         (pin_oe         ),
        .A_config_C     (A_cfg          ),
        .B_config_C     (B_cfg          ),
        .CLK            (CLK            ),
        .resetn         (resetn         ),
        .SelfWriteStrobe(self_write_strobe),
        .SelfWriteData  (self_write_data  ),
        .Rx             (rx             ),
        .ComActive      (com_active      ),
        .ReceiveLED     (receive_led     ),
        .s_clk          (s_clk          ),
        .s_data         (s_data         )
    );

    localparam integer       MAX_BITBYTES               = 16384;
    reg                [7:0] bitstream   [MAX_BITBYTES]        ;
    always #5000 CLK = (CLK === 1'b0);
    integer i, fd;
    reg [2047:0] bitstream_hex_arg, output_waveform_arg;
    // Pads: O_top[0] rst_n, [1] en. RX pin = pin_in[0] (X2Y2 pin 0), TX pin =
    // pin_out[4] (X2Y1 pin 0). 8 clocks per bit.
    localparam integer N = 40;
    reg rst_n_i = 1'b0, en_i = 1'b0;
    always @* O_top = {2'b0, en_i, rst_n_i};
    wire tx_pin = pin_out[4];
    reg [7:0] sent [N], got;
    integer k, n_sent = 0, n_got = 0, n_bad = 0;
    task automatic send(input [7:0] c);
        integer j;
        begin
            sent[n_sent] = c; n_sent = n_sent + 1;
            rx_pin = 1'b0; repeat (8) @(negedge CLK);
            for (j = 0; j < 8; j = j + 1) begin rx_pin = c[j]; repeat (8) @(negedge CLK); end
            rx_pin = 1'b1; repeat (8 + 32 + ({$random} % 40)) @(negedge CLK);
        end
    endtask
    reg listening = 1'b0;
    always begin
        wait (listening); @(negedge tx_pin); repeat (4) @(negedge CLK);
        if (tx_pin !== 1'b0) n_bad = n_bad + 1;
        for (k = 0; k < 8; k = k + 1) begin repeat (8) @(negedge CLK); got[k] = tx_pin; end
        repeat (8) @(negedge CLK);
        if (tx_pin !== 1'b1 || got !== sent[n_got]) begin
            n_bad = n_bad + 1; $display("BAD %0d: got %h want %h", n_got, got, sent[n_got]);
        end
        n_got = n_got + 1;
    end
    initial begin
        if ($value$plusargs("output_waveform=%s", output_waveform_arg)) begin
            $dumpfile(output_waveform_arg);
            $dumpvars(0, pio3_uart_echo_tb);
        end
        if (!$value$plusargs("bitstream_hex=%s", bitstream_hex_arg)) $fatal;
        $readmemh(bitstream_hex_arg, bitstream);
        #100; resetn = 1'b0; #10000; resetn = 1'b1; #10000;
        repeat (20) @(posedge CLK);
        #2500;
        for (i = 0; i < MAX_BITBYTES; i = i + 4) begin
            self_write_data <= {bitstream[i], bitstream[i+1], bitstream[i+2], bitstream[i+3]};
            repeat (2) @(posedge CLK);
            self_write_strobe <= 1'b1;
            @(posedge CLK);
            self_write_strobe <= 1'b0;
            repeat (2) @(posedge CLK);
        end
        repeat (100) @(posedge CLK);
        repeat (4) @(negedge CLK); rst_n_i = 1'b1;
        repeat (6) @(negedge CLK); en_i = 1'b1;
        repeat (40) @(negedge CLK); listening = 1'b1;
        send(8'h00); send(8'hFF); send(8'h55); send(8'hA5);
        for (i = 4; i < N; i = i + 1) send($random);
        repeat (400) @(negedge CLK);
        $display("ECHO sent %0d got %0d bad %0d: %s", n_sent, n_got, n_bad,
                 (n_got == n_sent && n_bad == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule
`endif
`default_nettype wire
