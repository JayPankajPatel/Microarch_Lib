"""Endpoint directed token and packet smoke test, DEVICE_ID=1."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

IDLE, START, CONTINUE, END = range(4)


@cocotb.test()
async def token_and_packet_paths(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    dut.bus_in.value = 0
    dut.tx_valid.value = 0
    dut.tx_destination.value = 2
    dut.tx_command.value = 0x20
    dut.tx_length.value = 2
    dut.tx_payload.value = 0xBBAA
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    await FallingEdge(dut.clk)
    dut.rst.value = 0

    async def step(ctrl, data, expected, accept=0, conflict=0, done=0):
        dut.bus_in.value = (ctrl << 8) | data
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        assert int(dut.bus_out.value) == expected
        assert int(dut.tx_accept.value) == accept
        assert int(dut.tx_conflict.value) == conflict
        assert int(dut.request_done.value) == done
        await FallingEdge(dut.clk)

    # Long foreign packet, token unchanged.
    await step(START, 0x82, (START << 8) | 0x82)
    await step(CONTINUE, 0x30, (CONTINUE << 8) | 0x30)
    await step(CONTINUE, 0x40, (CONTINUE << 8) | 0x40)
    await step(CONTINUE, 0x44, (CONTINUE << 8) | 0x44)
    await step(END, 0x55, (END << 8) | 0x55)
    # Capture token for local request, release after END while response delayed.
    await step(START, 0x81, 0)
    await step(CONTINUE, 0x30, 0)
    await step(END, 0, 0, done=1)
    await step(IDLE, 0, 0x80)
    # Idle-token capture starts contiguous transmission.
    dut.tx_valid.value = 1
    await step(IDLE, 0x80, (START << 8) | 2, accept=1)
    dut.tx_valid.value = 0
    await step(IDLE, 0, (CONTINUE << 8) | 1)
    await step(IDLE, 0, (CONTINUE << 8) | 0x20)
    await step(IDLE, 0, (CONTINUE << 8) | 0xAA)
    await step(IDLE, 0, (END << 8) | 0xBB)
    # A continuously asserted request must not prevent token release.
    dut.tx_valid.value = 1
    await step(IDLE, 0, 0x80)
    dut.tx_valid.value = 0
    # Capture a foreign packet's token, forwarding all bytes through END.
    dut.tx_valid.value = 1
    dut.tx_length.value = 0
    await step(START, 0x82, (START << 8) | 0x02)
    await step(CONTINUE, 0x33, (CONTINUE << 8) | 0x33)
    await step(CONTINUE, 0x40, (CONTINUE << 8) | 0x40)
    await step(END, 0x55, (END << 8) | 0x55)
    await step(IDLE, 0, (START << 8) | 2, accept=1)
    dut.tx_valid.value = 0
    await step(IDLE, 0, (CONTINUE << 8) | 1)
    await step(IDLE, 0, (END << 8) | 0x20)
    await step(IDLE, 0, 0x80)
    # Malformed local packet followed by an idle token must not erase it.
    await step(START, 0x01, 0)
    await step(IDLE, 0x80, 0x80)
    # Non-idle input during TX is flagged; no buffering is promised.
    dut.tx_valid.value = 1
    dut.tx_length.value = 0
    await step(IDLE, 0x80, (START << 8) | 2, accept=1)
    dut.tx_valid.value = 0
    await step(START, 0x02, (CONTINUE << 8) | 1, conflict=1)
