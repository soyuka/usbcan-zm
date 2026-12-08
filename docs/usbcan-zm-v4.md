# ManoMano USB-CAN adapter (志明电子 / Zhiming Electronics USB-CAN-V6.0): serial protocol V4.0

French lab notes: [notes-2026-10.md](notes-2026-10.md) (purchase, teardown, history), [banc-usbcan.md](banc-usbcan.md) (bench).

Verified in internal loopback on 2026-11-03 (adapter alone, loopback + silent mode, nothing on a bus). Transmission on a real bus not tested yet (vLinker + Rigol bench still to do). Context, purchase, research: [notes-2026-10.md](notes-2026-10.md). Documentation pages: `vendor/zm-protocole-v6/`.

Documentation source: "USB-CAN 转换器通信协议 V4.0 2019.10.29" (USB-CAN converter communication protocol V4.0, 2019-10-29), public preview `https://wenku.csdn.net/doc/86k5vf4xhb` (sections 0x01-0x03 only), file `USB_CAN通信协议 V4.0_2019.10.29.docx` from the 2019 Baidu pack `https://pan.baidu.com/s/1Qnecft9ewQlAp1WOgTbXhA` (code `mssf`, `USB_CAN/通信协议(用于二次开发)/`, i.e. communication protocol for secondary development). The V6 doc (pack "按键版", i.e. button version, frames `55 AA … 5A`) does NOT apply: no response was obtained when testing it.

## Frame

- `/dev/ttyUSB0` (CH340), 460800 8N1. 30 fixed bytes, unused ones set to 0.
- Host to adapter: `55 AA <fn> …`. Adapter to host: `AA 55 <type> …`.
- b28 = sum(b0..b27) & 0xFF (header included), b29 = `88`.

## Host to adapter

- `01` settings: b3 mode (00 normal, 01 loopback, 02 silent, 03 loopback + silent), b4 tBS1, b5 tBS2, b6 BRP high, b7 BRP low, b8 auto-retransmission (0 yes, 1 no), b9..b11 `77 88 99` (taken from the doc, role unknown, variant without them not tested).
  Bit rate = 36 MHz / ((BRP+1)(tBS1+tBS2+3)). 500k: `55 aa 01 00 0d 02 00 03 00 77 88 99 00…00 aa 88` (tBS1 13, tBS2 2, BRP 3, sample point 83 %).
- `02` filter: b3 number (0-13), b4 on/off, b5..b8 ID, b9..b12 MASK (32 bits, most significant byte first). At startup filter 0 lets everything through.
- `03` transmit: STM32 bxCAN registers, most significant byte first: b3..b6 TIR, b7..b10 TDTR, b11..b14 TDHR, b15..b18 TDLR.
  - TIR = StdId<<21 (or ExtId<<3) | IDE<<2 | RTR<<1 | TXRQ (bit 0, set to 1 in our tests).
  - TDTR = DLC (bits 3..0).
  - TDLR = d0 | d1<<8 | d2<<16 | d3<<24, TDHR = d4 … d7: on the wire b11..b18 = d7 d6 … d0.
- `04` software reset, `05` counter reset: cited by the doc, format not seen.

## Adapter to host

- `01` status (~2 Hz): b10..b12 bit rate (big endian), b25 mode, b16 and b20 increase by 1 per transmitted frame (probably transmissions / successes), b26 = 01 (unknown).
- `02` (~2 Hz): b3..b6 counter that grows on the car, b7..b8 `46 D1` (unknown).
- `03` received frame: b3..b6 RIR (StdId = RIR>>21, ExtId = RIR>>3, IDE = bit 2, RTR = bit 1), b7..b10 RDTR (DLC = b10 & 0x0F), b11..b18 = d7 … d0, b19..b22 received frame counter.
  - **Bytes beyond the DLC and those of an RTR frame are mailbox leftovers** (seen: DLC 0 gives `db 89 8a …`, RTR gives the data of the previous frame): keep only the first DLC bytes.

## Tests

- `../bench/usbcan_v4_loopback.py`: first test (checksum variants, 0x01, return to 500k).
- `../bench/usbcan_v4_loopback_variants.py`: std 123/7FF/000, RTR, extended 18DAF110 / 1FFFFFFF / RTR, DLC 0..8, all came back identical. Log `../logs/20261103-*-usbcan-v4-loopback-variants.log`.
- After each test the adapter is put back in normal mode at 500k (status read back).

## SocketCAN bridge: `usbcan_bridge.py`

Tests: `python -m pytest tests/test_usbcan_bridge.py` from the repo root (22 tests, real bench frames).

```
sudo modprobe vcan
sudo ip link add dev usbcan0 type vcan
sudo ip link set up usbcan0
python usbcan_bridge.py --iface usbcan0                      # listen only: silent mode, no transmit, no ACK
python usbcan_bridge.py --iface usbcan0 --allow-tx 601,7E0  # normal mode, transmits only these IDs (8 digits = extended)
python usbcan_bridge.py --iface usbcan0 --loopback --allow-tx 123  # bench: loopback + silent, nothing leaves
```

- Frames sent on `usbcan0` by other programs (`cansend`, python-can, …) go to the bus only if their ID is in `--allow-tx`, otherwise `tx refused` on stderr. Empty list = silent mode (the adapter does not even ACK).
- On exit (Ctrl-C, SIGTERM) the adapter is put back in silent mode.
- **A 2 ms gap is enforced between two serial commands**: without it, about 1 frame in 3 is lost when they follow each other at ~1 ms (std then extended). With it: 100/100 on the bench (log `../logs/20261103-121313-usbcan-bridge-loopback-paced.*`). Ceiling ~500 frames/s on transmit.
- Verified in internal loopback on 2026-11-03: std, extended, RTR (DLC kept), DLC 0..8, bursts. Not on a real bus yet.
- Bit rates other than 500k: computed from the formula, not verified.
