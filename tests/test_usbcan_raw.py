import os
from collections import Counter

from usbcan_raw import checksum_ok, decode_frame, split_packets

CAPTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'logs', '20261029-170132-usbcan-raw-460800.bin')


def make_packet(id_bytes, data_reversed, counter=1):
    p = bytearray(30)
    p[0:3] = b'\xaa\x55\x03'
    p[3:5] = id_bytes
    p[10] = 0x08
    p[11:19] = data_reversed
    p[19:23] = counter.to_bytes(4, 'big')
    p[28] = sum(p[:28]) & 0xFF
    p[29] = 0x88
    return bytes(p)


def test_decode_id_and_data():
    p = make_packet(b'\x24\x60', bytes.fromhex('8877665544332211'), 5)
    assert checksum_ok(p)
    can_id, data, counter = decode_frame(p)
    assert can_id == 0x123
    assert data == bytes.fromhex('1122334455667788')
    assert counter == 5


def test_decode_max_id():
    p = make_packet(b'\xff\xe0', bytes(8))
    assert decode_frame(p)[0] == 0x7FF


def test_resync():
    p = make_packet(b'\x24\x60', bytes.fromhex('8877665544332211'))
    packets, rest = split_packets(b'\x00\xaa\x01\x55\xaa' + p + p[:10])
    assert packets == [p]
    assert rest == p[:10]


def test_real_capture():
    with open(CAPTURE, 'rb') as f:
        packets, _ = split_packets(f.read())
    frames = [p for p in packets if p[2] == 0x03]
    ids = Counter(decode_frame(p)[0] for p in frames)
    assert set(ids) == set(range(0x601, 0x60F)) | {0x681}, sorted(map(hex, ids))
    by_id = {}
    for p in frames:
        can_id, data, _ = decode_frame(p)
        by_id.setdefault(can_id, set()).add(data)
    assert by_id[0x601] == {bytes.fromhex('F1000A01FFFFFFFF')}, by_id[0x601]
    assert by_id[0x681] == {bytes.fromhex('F00A0A01FFFFFFFF')}, by_id[0x681]
