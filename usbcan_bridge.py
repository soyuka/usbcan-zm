import argparse
import selectors
import signal
import socket
import struct
import sys
import time

import serial

# ManoMano USB-CAN (志明 V4.0 serial protocol) <-> SocketCAN interface, protocol in docs/usbcan-zm-v4.md
BAUD = 460800
MODE_NORMAL, MODE_LOOPBACK, MODE_SILENT, MODE_LOOPBACK_SILENT = 0, 1, 2, 3
# rate -> (tBS1, tBS2, BRP), rate = 36 MHz / ((BRP + 1) * (tBS1 + tBS2 + 3)); only 500k checked on hardware
BITRATES = {
    1000000: (5, 1, 3),
    500000: (13, 2, 3),
    250000: (13, 2, 7),
    125000: (13, 2, 15),
}
CAN_EFF_FLAG, CAN_RTR_FLAG = 0x80000000, 0x40000000
CAN_FRAME = struct.Struct('=IB3x8s')


def packet(fields):
    b = bytearray(30)
    b[0], b[1] = 0x55, 0xAA
    for i, v in fields.items():
        b[i] = v
    b[28] = sum(b[:28]) & 0xFF
    b[29] = 0x88
    return bytes(b)


def config(rate, mode):
    if rate not in BITRATES:
        raise ValueError(f'unsupported bitrate {rate}')
    tbs1, tbs2, brp = BITRATES[rate]
    return packet({2: 0x01, 3: mode, 4: tbs1, 5: tbs2, 6: brp >> 8, 7: brp & 0xFF, 8: 0,
                   9: 0x77, 10: 0x88, 11: 0x99})


def encode(can_id, data, ext=False, rtr=False, dlc=None):
    tir = (can_id << 3 if ext else can_id << 21) | ext << 2 | rtr << 1 | 1
    d = (bytes(data) + bytes(8))[:8]
    fields = {2: 0x03}
    regs = (tir, len(data) if dlc is None else dlc, int.from_bytes(d[4:], 'little'), int.from_bytes(d[:4], 'little'))
    for n, reg in enumerate(regs):
        for k, byte in enumerate(reg.to_bytes(4, 'big')):
            fields[3 + 4 * n + k] = byte
    return packet(fields)


def decode(p):
    if p[2] != 0x03:
        return None
    rir = int.from_bytes(p[3:7], 'big')
    ext, rtr = bool(rir & 4), bool(rir & 2)
    can_id = rir >> 3 if ext else rir >> 21
    dlc = min(p[10] & 0x0F, 8)
    data = b'' if rtr else p[18:10:-1][:dlc]
    return can_id, ext, rtr, data


def to_socketcan(p):
    frame = decode(p)
    if frame is None:
        return None
    return pack_frame(*frame, dlc=min(p[10] & 0x0F, 8) if frame[2] else None)


def status(p):
    if p[2] != 0x01:
        return None
    return int.from_bytes(p[10:13], 'big'), p[25]


class Parser:
    def __init__(self):
        self.buf = b''

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            i = self.buf.find(b'\xaa\x55')
            if i < 0:
                self.buf = self.buf[-1:]
                return out
            if len(self.buf) - i < 30:
                self.buf = self.buf[i:]
                return out
            p = self.buf[i:i + 30]
            if p[29] == 0x88:
                out.append(p)
                self.buf = self.buf[i + 30:]
            else:
                self.buf = self.buf[i + 1:]


def pack_frame(can_id, ext, rtr, data, dlc=None):
    raw_id = can_id | (CAN_EFF_FLAG if ext else 0) | (CAN_RTR_FLAG if rtr else 0)
    return CAN_FRAME.pack(raw_id, len(data) if dlc is None else dlc, (bytes(data) + bytes(8))[:8])


def unpack_frame(f):
    raw_id, dlc, data = CAN_FRAME.unpack(f[:CAN_FRAME.size])
    ext, rtr = bool(raw_id & CAN_EFF_FLAG), bool(raw_id & CAN_RTR_FLAG)
    can_id = raw_id & (0x1FFFFFFF if ext else 0x7FF)
    return can_id, ext, rtr, b'' if rtr else data[:min(dlc, 8)]


def ext_key(can_id):
    return can_id | CAN_EFF_FLAG


def parse_allow(text):
    allow = set()
    for tok in filter(None, (t.strip() for t in text.split(','))):
        digits = tok[2:] if tok.lower().startswith('0x') else tok
        can_id = int(digits, 16)
        if len(digits) > 3:
            if can_id > 0x1FFFFFFF:
                raise ValueError(f'extended id out of range: {tok}')
            allow.add(ext_key(can_id))
        else:
            if can_id > 0x7FF:
                raise ValueError(f'standard id out of range: {tok}')
            allow.add(can_id)
    return allow


def to_serial(frame, allow):
    can_id, ext, rtr, data = unpack_frame(frame)
    if (ext_key(can_id) if ext else can_id) not in allow:
        return None
    dlc = CAN_FRAME.unpack(frame[:CAN_FRAME.size])[1] if rtr else None
    return encode(can_id, data, ext=ext, rtr=rtr, dlc=dlc)


class Pacer:
    # back-to-back 30-byte commands lose about 1 in 3 frames (loopback bench 2026-11-03)
    def __init__(self, gap=0.002, clock=time.monotonic):
        self.gap, self.clock, self.last = gap, clock, None

    def wait(self):
        if self.last is None:
            return 0
        return max(0.0, self.last + self.gap - self.clock())

    def sent(self):
        self.last = self.clock()


def fmt(can_id, ext, rtr, data):
    ident = f'{can_id:08X}' if ext else f'{can_id:03X}'
    return f"{ident} {'R' if rtr else data.hex(' ').upper()}"


def log(line):
    print(f'{time.strftime("%H:%M:%S")} {line}', file=sys.stderr, flush=True)


def wait_status(ser, parser, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for p in parser.feed(ser.read(4096)):
            st = status(p)
            if st:
                return st
    return None


def main():
    ap = argparse.ArgumentParser(description='ManoMano USB-CAN <-> SocketCAN bridge')
    ap.add_argument('--serial', default='/dev/ttyUSB0')
    ap.add_argument('--iface', default='usbcan0', help='existing vcan interface')
    ap.add_argument('--bitrate', type=int, default=500000, choices=sorted(BITRATES))
    ap.add_argument('--allow-tx', default='', help='ids allowed on the bus, cansend style: 601,7E0,18DAF110')
    ap.add_argument('--loopback', action='store_true', help='bench self-test: loopback + silent, nothing reaches the bus')
    args = ap.parse_args()

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    allow = parse_allow(args.allow_tx)
    mode = MODE_LOOPBACK_SILENT if args.loopback else MODE_NORMAL if allow else MODE_SILENT
    ser = serial.Serial(args.serial, BAUD, timeout=0.05)
    parser = Parser()
    ser.write(config(args.bitrate, mode))
    st = wait_status(ser, parser)
    if st != (args.bitrate, mode):
        log(f'adapter status {st} != expected {(args.bitrate, mode)}')
        return 1
    log(f'{args.serial} {args.bitrate} bit/s mode {mode} <-> {args.iface}, tx allow '
        f'{sorted(hex(i) for i in allow) or "none (silent, no ACK)"}')

    sock = socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    sock.bind((args.iface,))
    pacer = Pacer()
    sel = selectors.DefaultSelector()
    ser.timeout = 0
    sel.register(ser, selectors.EVENT_READ, 'serial')
    sel.register(sock, selectors.EVENT_READ, 'can')
    try:
        while True:
            for key, _ in sel.select():
                if key.data == 'serial':
                    for p in parser.feed(ser.read(4096)):
                        frame = to_socketcan(p)
                        if frame:
                            sock.send(frame)
                else:
                    f = sock.recv(CAN_FRAME.size)
                    out = to_serial(f, allow)
                    if out is None:
                        log(f'tx refused {fmt(*unpack_frame(f))}')
                    else:
                        time.sleep(pacer.wait())
                        ser.write(out)
                        pacer.sent()
    except KeyboardInterrupt:
        pass
    finally:
        ser.write(config(args.bitrate, MODE_SILENT))
        ser.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())
