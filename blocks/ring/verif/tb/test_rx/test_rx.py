"""RX sequencing and registered forwarding smoke test."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

IDLE, START, CONTINUE, END = range(4)


@cocotb.test()
async def packet_sequences(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    dut.bus_in.value = 0
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    assert int(dut.bus_out.value) == 0
    assert int(dut.request_done.value) == 0
    await FallingEdge(dut.clk)
    dut.rst.value = 0

    async def step(control, data, done=0, valid=0, payload=None, consumed=False):
        word = (control << 8) | data
        dut.bus_in.value = word
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")
        assert int(dut.bus_out.value) == (0 if consumed else word), "ring output"
        assert int(dut.request_done.value) == done, "request_done"
        assert int(dut.payload_valid.value) == valid, "payload_valid"
        if payload is not None:
            assert int(dut.payload_data.value) == payload
        await FallingEdge(dut.clk)

    await step(START, 0x00, consumed=True)
    await step(CONTINUE, 0x31, consumed=True)
    await step(END, 0x02, done=1, consumed=True)
    assert int(dut.request_source.value) == 0x31
    assert int(dut.request_command.value) == 0x02
    await step(IDLE, 0)
    await step(START, 0x00, consumed=True)
    await step(CONTINUE, 0x32, consumed=True)
    await step(CONTINUE, 0x43, consumed=True)
    await step(CONTINUE, 0xAA, valid=1, payload=0xAA, consumed=True)
    await step(END, 0x55, done=1, valid=1, payload=0x55, consumed=True)
    await step(IDLE, 0)
    await step(START, 0x81)
    await step(CONTINUE, 0x33)
    await step(CONTINUE, 0x40)
    await step(END, 0xCC)
    await step(START, 0x00, consumed=True)
    await step(IDLE, 0, consumed=True)
    await step(START, 0x00, consumed=True)
    await step(CONTINUE, 0x34, consumed=True)
    await step(END, 0x00, done=1, consumed=True)
