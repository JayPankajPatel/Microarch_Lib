import final_project_pkg::*;
module rx #(parameter logic [6:0] DEVICE_ID = 7'h00) (
  input logic clk, rst, input ring_bus_t bus_in, output ring_bus_t bus_out,
  output logic request_done, output source_t request_source,
  output cmd_regaux_t request_command, output logic payload_valid,
  output logic [7:0] payload_data
);
  typedef struct packed {
    rx_state_t rx_state; logic addressed_to_me; source_t source;
    cmd_regaux_t command; ring_bus_t bus_out; logic request_done;
    logic payload_valid; logic [7:0] payload_data;
  } state_t;
  state_t r, rin;
  always_comb begin
    rin = r;
    rin.bus_out = bus_in;
    rin.request_done = 1'b0;
    rin.payload_valid = 1'b0;
    // The destination is present only in START; retain the choice through END.
    if ((r.rx_state != WAIT_START) && r.addressed_to_me) begin
      rin.bus_out = '0; // IDLE, token clear
    end
    case (r.rx_state)
      WAIT_START: if (bus_in.control == START) begin
        rin.addressed_to_me = (bus_in.data.tok_dest.destination == DEVICE_ID);
        if (bus_in.data.tok_dest.destination == DEVICE_ID) begin
          rin.bus_out = '0; // Consume START too
        end
        rin.rx_state = GET_SOURCE;
      end
      GET_SOURCE: if (bus_in.control == CONTINUE) begin
        rin.source = bus_in.data.source;
        rin.rx_state = GET_COMMAND;
      end else rin.rx_state = WAIT_START;
      GET_COMMAND: if ((bus_in.control == CONTINUE) || (bus_in.control == END)) begin
        rin.command = bus_in.data.cmd_regaux;
        if (bus_in.control == END) begin
          rin.request_done = r.addressed_to_me;
          rin.rx_state = WAIT_START;
        end else rin.rx_state = GET_DATA;
      end else rin.rx_state = WAIT_START;
      GET_DATA: if ((bus_in.control == CONTINUE) || (bus_in.control == END)) begin
        if (r.addressed_to_me) begin
          rin.payload_data = bus_in.data.raw;
          rin.payload_valid = 1'b1;
        end
        if (bus_in.control == END) begin
          rin.request_done = r.addressed_to_me;
          rin.rx_state = WAIT_START;
        end
      end else rin.rx_state = WAIT_START;
      default: rin.rx_state = WAIT_START;
    endcase
  end
  always_ff @(posedge clk) begin
    if (rst) r <= '0;
    else r <= rin;
  end
  always_comb begin
    bus_out = r.bus_out;
    request_done = r.request_done;
    request_source = r.source;
    request_command = r.command;
    payload_valid = r.payload_valid;
    payload_data = r.payload_data;
  end
endmodule : rx
