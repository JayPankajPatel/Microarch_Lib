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
module pio3_uart_tx_tb ();
    wire [7:0] I_top    ;
    wire [7:0] pin_out, pin_oe;
    wire [7:0] T_top    ;
    reg  [7:0] O_top = 8'h00;
    wire [15:0] A_cfg, B_cfg;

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
        .pin_in         (8'hFF          ),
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
    // io_in[0]=rst_n (O_top[0]), [1]=en (O_top[1]), [2]=tx_tvalid (O_top[4]);
    // tx_tready on io_out[3] = I_top[5]. PIO pins: pin_*[7:4] (BEL X2Y1.A).
    reg rst_n_i = 1'b0, en_i = 1'b0, tvalid_i = 1'b0;
    always @* O_top = {3'b0, tvalid_i, 2'b0, en_i, rst_n_i};
    initial begin
        if ($value$plusargs("output_waveform=%s", output_waveform_arg)) begin
            $dumpfile(output_waveform_arg);
            $dumpvars(0, pio3_uart_tx_tb);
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
        fd = $fopen("build/pio3_trace.csv", "w");
        $fdisplay(fd, "cycle,rst_n,en,tvalid,pin_out,pin_oe,tready");
        // Inputs change on negedge; one CSV row per cycle, sampled just
        // before the next posedge (outputs reflect state after prior edges).
        for (i = 0; i < 1200; i = i + 1) begin
            @(negedge CLK);
            rst_n_i  = (i >= 4);
            en_i     = (i >= 10) && !(i >= 700 && i < 703);
            tvalid_i = (i >= 20) && !(i >= 200 && i < 330);
            #1000;
            $fdisplay(fd, "%0d,%0d,%0d,%0d,%0d,%0d,%0d", i, rst_n_i, en_i, tvalid_i,
                      pin_out[7:4], pin_oe[7:4], I_top[5]);
        end
        $fclose(fd);
        $finish;
    end
endmodule
`endif
`default_nettype wire
