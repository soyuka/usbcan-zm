import sys
import time

import serial


def pkt(fields: dict[int, int], cks_from: int = 0) -> bytes:
    b = bytearray(30)
    b[0], b[1] = 0x55, 0xAA
    for i, v in fields.items():
        b[i] = v
    b[28] = sum(b[cks_from:28]) & 0xFF
    b[29] = 0x88
    return bytes(b)


def config(mode, tbs1=13, tbs2=4, brp=4, no_retx=0, magic=True, cks_from=0):
    f = {2: 0x01, 3: mode, 4: tbs1, 5: tbs2, 6: brp >> 8, 7: brp & 0xFF, 8: no_retx}
    if magic:
        f.update({9: 0x77, 10: 0x88, 11: 0x99})
    return pkt(f, cks_from)


def send(std_id, data, txrq=1, cks_from=0):
    tir = (std_id << 21) | txrq
    tdtr = len(data)
    d = list(data) + [0] * (8 - len(data))
    tdlr = d[0] | d[1] << 8 | d[2] << 16 | d[3] << 24
    tdhr = d[4] | d[5] << 8 | d[6] << 16 | d[7] << 24
    f = {2: 0x03}
    for base, reg in ((3, tir), (7, tdtr), (11, tdhr), (15, tdlr)):
        for k in range(4):
            f[base + k] = (reg >> (24 - 8 * k)) & 0xFF
    return pkt(f, cks_from)


def read_pkts(s, sec):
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


def show(tag, pkts):
    seen = {}
    for p in pkts:
        if p[2] == 3:
            print(f"  {tag} RX03 {p.hex(' ')}")
        else:
            seen[p[2]] = p
    for t, p in sorted(seen.items()):
        print(f"  {tag} type{t:02x} {p.hex(' ')}")


s = serial.Serial(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0", 460800, timeout=0.05)
show("idle", read_pkts(s, 1.2))

attempts = [
    ("cks b0, magic", dict(magic=True, cks_from=0)),
    ("cks b2, magic", dict(magic=True, cks_from=2)),
    ("cks b0, no magic", dict(magic=False, cks_from=0)),
    ("cks b2, no magic", dict(magic=False, cks_from=2)),
]
for name, kw in attempts:
    c = config(0x03, **kw)
    print(f"[{name}] config loopback+silent: {c.hex(' ')}")
    s.write(c)
    s.flush()
    show("after-cfg", read_pkts(s, 1.2))
    for txrq in (1, 0):
        f = send(0x123, bytes.fromhex("1122334455667788"), txrq=txrq, cks_from=kw["cks_from"])
        print(f"[{name}] send txrq={txrq}: {f.hex(' ')}")
        s.write(f)
        s.flush()
        pk = read_pkts(s, 0.8)
        hits = [p for p in pk if p[2] == 3]
        show("after-tx", pk)
        if hits:
            print("LOOPBACK RX OK")
            break
    else:
        continue
    break

restore = config(0x00, magic=True, cks_from=0)
print(f"restore normal 500k: {restore.hex(' ')}")
s.write(restore)
s.flush()
show("restored", read_pkts(s, 1.2))
s.close()
