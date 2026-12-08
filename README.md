# ZM.ELEC USB-CAN-V6.0 (CH340N + STM32F103) adapter notes and SocketCAN bridge

Reverse-engineering notes, a protocol description and a SocketCAN bridge for a cheap USB-CAN adapter sold on ManoMano as a "CANable". It is not a CANable: it is a ZM.ELEC (志明电子) board with a proprietary serial protocol.

![Opened board: U4 CH340N, U2 STM32F103C6T6A, U1 SIT1050, unpopulated 4-hole header P1](docs/photos/carte-ouverte-20261030.jpg)

Back of the board (silkscreen `USB-CAN-V6.0`, `ZM.ELEC`): [docs/photos/carte-dos-20261103.jpg](docs/photos/carte-dos-20261103.jpg).

## Not a CANable

The listing claimed a CANable-type adapter, an isolated ADM3053 transceiver, a `RES` 120 ohm termination jumper, an open source project base and a native CAN device on the host. What the board actually is:

- U4 CH340N USB-serial bridge, enumerates as USB `1a86:7523` (`/dev/ttyUSB*`). No `gs_usb`, no `can0`.
- U2 STM32F103C6T6A (LQFP48), U1 SIT1050 CAN transceiver, not isolated: the CAN ground is the PC ground.
- No termination jumper. P1 is an unpopulated 4-hole header, probably SWD (not verified).
- No documentation or software in the box. The vendor protocol is proprietary and undocumented publicly.
- candleLight/gs_usb firmware is not an option: it needs the STM32's native USB, and here USB goes through the CH340.

## Protocol summary

Full description, with the evidence: [docs/usbcan-zm-v4.md](docs/usbcan-zm-v4.md). The documentation that matches this firmware is the vendor's "USB-CAN 转换器通信协议 V4.0 2019.10.29". The V6 documents in `docs/vendor/zm-protocole-v6/` do not match: no response was obtained to V6 frames.

- Serial 460800 8N1, fixed 30-byte frames, unused bytes 0.
- Host to adapter: `55 AA <fn> ...`. Adapter to host: `AA 55 <type> ...`.
- Checksum: byte 28 = `sum(b0..b27) & 0xFF` (header included), byte 29 = `88`.
- Host commands: `01` settings (mode normal / loopback / silent / loopback + silent, bit timing, auto-retransmission), `02` filter, `03` transmit. `04` (software reset) and `05` (counter reset) are cited by the doc, format not seen.
- Bit rate = 36 MHz / ((BRP+1)(tBS1+tBS2+3)). 500 kbit/s = tBS1 13, tBS2 2, BRP 3.
- `03` transmit and receive use raw STM32 bxCAN registers (TIR/TDTR/TDHR/TDLR, big endian). Data bytes are therefore stored reversed on the wire (`11 22 ... 88` is sent and received as `88 77 ... 11`). Bytes beyond the DLC in a received frame are leftovers from the mailbox: keep only the first DLC bytes.
- Adapter to host: `01` status (~2 Hz, bit rate and mode), `02` counter (~2 Hz), `03` received frame.
- Two commands sent back to back lose about 1 frame in 3; a 2 ms gap between serial commands is required (100/100 frames on the bench with it). Ceiling about 500 frames/s on transmit.

Status:

- Reception was verified on a vehicle bus (500 kbit/s, 2026-10-29 capture in `logs/`). In normal mode the adapter ACKs bus frames, so it is not listen-only.
- Transmission was verified in internal loopback only (standard and extended IDs, RTR, DLC 0..8), with no frames on a real bus. A real-bus transmit test (ELM327 adapter as reference, scope as judge) is still pending in the notes.
- 2026-12-07: used in a car through `usbcan_bridge.py` in silent mode (receive only, no ACK) on a 250 kbit/s vehicle CAN (probably the body bus); frames received at 250k, nothing at 125k, 500k or 1M. Those captures belong to another project and are not in this repository.
- Bit rates other than 500 kbit/s are computed from the formula, not checked on hardware.

## Usage

Requires `pyserial`.

`usbcan_bridge.py` bridges the adapter to a SocketCAN (`vcan`) interface:

```
sudo modprobe vcan
sudo ip link add dev usbcan0 type vcan
sudo ip link set up usbcan0
python usbcan_bridge.py --iface usbcan0                          # listen only: silent mode, no TX, no ACK
python usbcan_bridge.py --iface usbcan0 --allow-tx 601,7E0       # normal mode, transmits only these IDs
python usbcan_bridge.py --iface usbcan0 --loopback --allow-tx 123  # bench: loopback + silent, nothing reaches the bus
```

- Options: `--serial` (default `/dev/ttyUSB0`), `--iface` (default `usbcan0`, must already exist), `--bitrate` (500000 default; 1000000, 500000, 250000, 125000), `--allow-tx`, `--loopback`.
- `--allow-tx` is a comma-separated list of hex IDs, `cansend` style (8 digits = extended). Frames written to the interface by other programs go to the bus only if their ID is listed; otherwise `tx refused` is printed on stderr. An empty list means silent mode: the adapter does not even ACK.
- On exit (Ctrl-C, SIGTERM) the adapter is put back in silent mode.

`usbcan_raw.py --file <capture.bin>` summarises a raw capture of the adapter's serial stream (per-ID counts, most frequent payloads, checksum mismatches).

## Tests

```
python -m pytest
```

`pytest.ini` points at `tests/` and adds the repo root to the path. The bridge tests use real frames captured on the bench.

## Layout

- `usbcan_bridge.py`, `usbcan_raw.py`: the tools above.
- `tests/`: pytest suite.
- `bench/`: loopback test scripts (`usbcan_v4_loopback.py`, `usbcan_v4_loopback_variants.py`).
- `docs/`: protocol, notes, photos.
  - `docs/usbcan-zm-v4.md`: protocol description (English).
  - `docs/photos/`: board photos.
  - `docs/vendor/`: manufacturer documents photographed from the vendor's file share (firmware upgrade notice, V6 protocol pages 1 to 7).
  - `docs/analysis/`: analysis script and write-up of the first car capture.
- `logs/`: raw captures and bench logs.

## Lab notes (French)

- [docs/notes-2026-10.md](docs/notes-2026-10.md): purchase, teardown, reverse-engineering history, vendor search.
- [docs/banc-usbcan.md](docs/banc-usbcan.md): bench setup used to look for the transmit format.
- [docs/analysis/ANALYSIS.md](docs/analysis/ANALYSIS.md): checksum and field analysis of the car capture.
