# Sample recordings

Made by the chip in simulation (RTL, `tt_top/cocotb/test_perturb.py` and `test_snapshot.py`, random seed 1, `TRACE_DIR` set) and
exported by `blocks/pio/sw/bus_trace.py`. No recording from silicon or a real board exists yet. The names are signals of the designs' PIO pins.

`*_recorded` and `spi_and_i2c` are what the recorder kept. The others are what the pins did while the chip played a changed recording.

Read by [sigrok](https://sigrok.org/) 0.8.0, which knows nothing of this project:

```
$ sigrok-cli -I vcd:downsample=20 -i spi_recorded.vcd -P spi:clk=SCK:mosi=MOSI:miso=MISO:cs=CS_n -A spi=mosi-data
97 5E 4F 9F E4 C4
$ sigrok-cli -I vcd:downsample=20 -i spi_one_bit_changed.vcd -P spi:clk=SCK:mosi=MOSI:cs=CS_n -A spi=mosi-data
97 5E 4F 9F E4 44
```

| File | sigrok's decoder | Result |
|---|---|---|
| `uart_recorded.vcd` | `uart:rx=UART:baudrate=115200`, `-A uart=rx-data` | `0F` |
| `uart_edge_0.3_bit_later.vcd` | the same | `0F` |
| `uart_edge_0.7_bit_later.vcd` | the same | `1F` |
| `spi_and_i2c.vcd` | `spi` as above and `i2c:scl=SCL:sda=SDA`, `-A i2c=addr-data` | SPI bytes, and I2C reads: address 50, register FE, repeated START, data 5A, NACK, STOP |

`spi_recorded.bin` is the memory itself, as `FAB0FABD` reads it. This makes the memory content that inverts its last byte's first bit (bit 40, counted from 0):

```
bus_trace.py flip spi_recorded.bin image.bin --clock 0 --data 1 --select 3 --bit 40 --pins 0 1 3
```

sigrok warns that few edges come per second of simulated time. That is right and harmless.
