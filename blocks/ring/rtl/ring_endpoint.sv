import final_project_pkg::*;

// First endpoint integration: one buffered outgoing packet of up to eight bytes.
// tx_valid and its fields must remain stable until tx_accept is asserted.
module ring_endpoint #(
  parameter logic [6:0] DEVICE_ID = 7'h00
) (
  input logic clk, rst,
  input ring_bus_t bus_in,
  output ring_bus_t bus_out,
  output logic request_done,
  output source_t request_source,
  output cmd_regaux_t request_command,
  output logic payload_valid,
  output logic [7:0] payload_data,
  input logic tx_valid,
  input logic [6:0] tx_destination,
  input cmd_regaux_t tx_command,
  input logic [3:0] tx_length,
  input logic [63:0] tx_payload,
  output logic tx_accept,
  output logic tx_conflict
);
  typedef enum logic [2:0] {TX_IDLE, TX_SOURCE, TX_COMMAND, TX_DATA} tx_state_t;
  typedef struct packed {
    rx_state_t rx_state;
    logic local_packet;
    source_t source;
    cmd_regaux_t command;
    logic request_done, payload_valid;
    logic [7:0] payload_data;
    logic has_token;
    logic must_release;
    tx_state_t tx_state;
    cmd_regaux_t tx_command;
    logic [3:0] tx_length, tx_index;
    logic [63:0] tx_payload;
    ring_bus_t bus_out;
    logic tx_accept, tx_conflict;
  } state_t;
  state_t r, rin;
  logic idle_token, safe_idle;

  always_comb begin
    rin = r;
    rin.bus_out = bus_in;
    rin.request_done = 1'b0;
    rin.payload_valid = 1'b0;
    rin.tx_accept = 1'b0;
    rin.tx_conflict = 1'b0;
    idle_token = (bus_in.control == IDLE) && bus_in.data.tok_dest.token;
    safe_idle = (r.rx_state == WAIT_START) && (bus_in.control == IDLE);

    if ((r.rx_state != WAIT_START) && r.local_packet &&
        ((bus_in.control == CONTINUE) || (bus_in.control == END))) rin.bus_out = '0;
    case (r.rx_state)
      WAIT_START: if (bus_in.control == START) begin
        rin.local_packet = (bus_in.data.tok_dest.destination == DEVICE_ID);
        if (bus_in.data.tok_dest.destination == DEVICE_ID) begin
          rin.bus_out = '0;
          if (bus_in.data.tok_dest.token) rin.has_token = 1'b1;
        end else if (bus_in.data.tok_dest.token && tx_valid &&
                     !r.has_token && (tx_length <= 8)) begin
          // Capture the token but finish forwarding this packet before TX.
          rin.has_token = 1'b1;
          rin.bus_out.data.tok_dest.token = 1'b0;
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
          rin.request_done = r.local_packet;
          rin.rx_state = WAIT_START;
        end else rin.rx_state = GET_DATA;
      end else rin.rx_state = WAIT_START;
      GET_DATA: if ((bus_in.control == CONTINUE) || (bus_in.control == END)) begin
        if (r.local_packet) begin
          rin.payload_data = bus_in.data.raw;
          rin.payload_valid = 1'b1;
        end
        if (bus_in.control == END) begin
          rin.request_done = r.local_packet;
          rin.rx_state = WAIT_START;
        end
      end else rin.rx_state = WAIT_START;
      default: rin.rx_state = WAIT_START;
    endcase

    // Incoming packets or tokens during TX are not buffered: flag the collision.
    if (r.tx_state != TX_IDLE) begin
      if ((bus_in.control != IDLE) || idle_token) rin.tx_conflict = 1'b1;
      rin.bus_out = '0;
      case (r.tx_state)
        TX_SOURCE: begin
          rin.bus_out.control = CONTINUE;
          rin.bus_out.data.source = {1'b0, DEVICE_ID};
          rin.tx_state = TX_COMMAND;
        end
        TX_COMMAND: begin
          rin.bus_out.control = (r.tx_length == 0) ? END : CONTINUE;
          rin.bus_out.data.cmd_regaux = r.tx_command;
          rin.tx_state = (r.tx_length == 0) ? TX_IDLE : TX_DATA;
          if (r.tx_length == 0) rin.must_release = 1'b1;
        end
        TX_DATA: begin
          rin.bus_out.control = (r.tx_index == r.tx_length - 1'b1) ? END : CONTINUE;
          rin.bus_out.data.raw = r.tx_payload[r.tx_index * 8 +: 8];
          if (r.tx_index == r.tx_length - 1'b1) begin
            rin.tx_state = TX_IDLE;
            rin.must_release = 1'b1;
          end else rin.tx_index = r.tx_index + 1'b1;
        end
        default: rin.tx_state = TX_IDLE;
      endcase
    end else if (safe_idle) begin
      if (r.has_token && r.must_release) begin
        if (idle_token) rin.tx_conflict = 1'b1;
        rin.bus_out = '0;
        rin.bus_out.data.tok_dest.token = 1'b1;
        rin.has_token = 1'b0;
        rin.must_release = 1'b0;
      end else if ((r.has_token || idle_token) && tx_valid && (tx_length <= 8)) begin
        rin.has_token = 1'b1;
        rin.tx_accept = 1'b1;
        rin.tx_command = tx_command;
        rin.tx_length = tx_length;
        rin.tx_payload = tx_payload;
        rin.tx_index = '0;
        rin.bus_out.control = START;
        rin.bus_out.data.tok_dest = {1'b0, tx_destination};
        rin.tx_state = TX_SOURCE;
        if (r.has_token && idle_token) rin.tx_conflict = 1'b1;
      end else if (r.has_token) begin
        // Do not silently merge a second token with the one we hold.
        if (idle_token) rin.tx_conflict = 1'b1;
        rin.bus_out = '0;
        rin.bus_out.data.tok_dest.token = 1'b1;
        rin.has_token = 1'b0;
      end
    end
  end
  always_ff @(posedge clk) begin
    if (rst) begin
      r <= '0;
      r.has_token <= (DEVICE_ID == 0);
    end else r <= rin;
  end
  assign bus_out = r.bus_out;
  assign request_done = r.request_done;
  assign request_source = r.source;
  assign request_command = r.command;
  assign payload_valid = r.payload_valid;
  assign payload_data = r.payload_data;
  assign tx_accept = r.tx_accept;
  assign tx_conflict = r.tx_conflict;
endmodule : ring_endpoint
