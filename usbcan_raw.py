import sys
from collections import Counter

PORT = '/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0'
BAUD = 460800
SIZE = 30


def checksum_ok(p):
    return sum(p[:28]) & 0xFF == p[28]


def split_packets(buf):
    packets = []
    i = 0
    while True:
        i = buf.find(b'\xaa\x55', i)
        if i < 0:
            return packets, buf[-1:] if buf.endswith(b'\xaa') else b''
        if len(buf) - i < SIZE:
            return packets, buf[i:]
        if buf[i + SIZE - 1] == 0x88:
            packets.append(buf[i:i + SIZE])
            i += SIZE
        else:
            i += 1


def decode_frame(p):
    can_id = (p[3] << 3) | (p[4] >> 5)
    return can_id, bytes(reversed(p[11:19])), int.from_bytes(p[19:23], 'big')


def hexs(data):
    return ' '.join(f'{b:02X}' for b in data)


def dump(path):
    with open(path, 'rb') as f:
        packets, _ = split_packets(f.read())
    stats = {}
    mismatches = 0
    for p in packets:
        if not checksum_ok(p):
            mismatches += 1
        if p[2] == 0x03:
            can_id, data, _ = decode_frame(p)
            stats.setdefault(can_id, Counter())[data] += 1
        elif p[2] == 0x01:
            print(f'STATUS bitrate {int.from_bytes(p[10:13], "big")}')
    for can_id in sorted(stats):
        print(f'{can_id:03X} count={sum(stats[can_id].values())} distinct={len(stats[can_id])}')
        for data, n in stats[can_id].most_common(10):
            print(f'    {hexs(data)}  x{n}')
    print(f'# checksum mismatches: {mismatches}')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--file':
        sys.exit('usage: usbcan_raw.py --file <capture.bin>')
    dump(sys.argv[2])
