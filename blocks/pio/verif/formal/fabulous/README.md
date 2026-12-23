`ConfigFSM.v`, `Frame_Select.v` and `Frame_Data_Reg.v` are FABulous 2.3.1's configuration logic,
byte for byte as it generates them into a project's `Fabric/` directory
(https://github.com/FPGA-Research/FABulous, Apache License 2.0, see `LICENSE`). They are the reference
the bitstream loader is proven against (ADR 0036). Verification only: they are not in the chip.
Do not edit them; replace them when the fabric moves to another FABulous version.
