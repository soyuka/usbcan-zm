import sys
import time

import serial


def pkt(fields: dict[int, int]) -> bytes:
    b = bytearray(30)
    b[0], b[1] = 0x55, 0xAA
    for i, v in fields.items():
        b[i] = v
    b[28] = sum(b[:28]) & 0xFF
    b[29] = 0x88
    return bytes(b)


def config(mode: int) -> bytes:
    return pkt({2: 0x01, 3: mode, 4: 13, 5: 2, 6: 0, 7: 3, 8: 0, 9: 0x77, 10: 0x88, 11: 0x99})


def send(can_id: int, data: bytes, ext: bool = False, rtr: bool = False, dlc: int | None = None) -> bytes:
    tir = (can_id << 3 if ext else can_id << 21) | ext << 2 | rtr << 1 | 1
    tdtr = len(data) if dlc is None else dlc
    d = list(data) + [0] * (8 - len(data))
    tdlr = d[0] | d[1] << 8 | d[2] << 16 | d[3] << 24
    tdhr = d[4] | d[5] << 8 | d[6] << 16 | d[7] << 24
    f = {2: 0x03}
    for base, reg in ((3, tir), (7, tdtr), (11, tdhr), (15, tdlr)):
        for k in range(4):
            f[base + k] = (reg >> (24 - 8 * k)) & 0xFF
    return pkt(f)


def read_pkts(s: serial.Serial, sec: float) -> list[bytes]:
    end = time.time() + sec
    buf = b""
    while time.time() < end:
        buf += s.read(4096)
    out = []
    i = buf.find(b"\xaa\x55")
    while i >= 0 and i + 30 <= len(buf):
        p = buf[i:i + 30]
        if p[29] == 0x88:
            out.append(p)
            i = buf.find(b"\xaa\x55", i + 30)
        else:
            i = buf.find(b"\xaa\x55", i + 1)
    return out


CASES = [
    ("std 123 8B", dict(can_id=0x123, data=bytes.fromhex("1122334455667788"))),
    ("std 7FF 1B", dict(can_id=0x7FF, data=b"\xa5")),
    ("std 000 0B", dict(can_id=0x000, data=b"")),
    ("std 601 RTR dlc8", dict(can_id=0x601, data=b"", rtr=True, dlc=8)),
    ("ext 18DAF110 8B", dict(can_id=0x18DAF110, data=bytes.fromhex("0102030405060708"), ext=True)),
    ("ext 1FFFFFFF 3B", dict(can_id=0x1FFFFFFF, data=b"\xde\xad\xbe", ext=True)),
    ("ext 00000001 RTR dlc2", dict(can_id=0x1, data=b"", ext=True, rtr=True, dlc=2)),
]

s = serial.Serial(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0", 460800, timeout=0.05)
s.write(config(0x03))
s.flush()
st = [p for p in read_pkts(s, 1.2) if p[2] == 1]
print("cfg loopback+silent, type01:", st[-1].hex(" ") if st else "none")
try:
    for name, kw in CASES:
        f = send(**kw)
        s.reset_input_buffer()
        s.write(f)
        s.flush()
        rx = [p for p in read_pkts(s, 0.6) if p[2] == 3]
        print(f"{name:22} TX {f[3:19].hex(' ')}")
        for p in rx:
            print(f"{'':22} RX {p[3:23].hex(' ')}")
        if not rx:
            print(f"{'':22} RX none")
finally:
    s.write(config(0x00))
    s.flush()
    st = [p for p in read_pkts(s, 1.2) if p[2] == 1]
    p = st[-1] if st else b""
    print("restored:", p.hex(" "), "bitrate", int.from_bytes(p[10:13], "big") if p else None, "mode", p[25] if p else None)
    s.close()
