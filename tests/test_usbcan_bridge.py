import struct

import pytest

import usbcan_bridge as ub


def wire(body_hex):
    b = bytearray(30)
    raw = bytes.fromhex(body_hex)
    b[:len(raw)] = raw
    b[28] = sum(b[:28]) & 0xFF
    b[29] = 0x88
    return bytes(b)


RX_STD_123 = bytes.fromhex('aa 55 03 24 60 00 00 00 00 00 08 88 77 66 55 44 33 22 11 00 00 00 01 00 00 00 00 00 f3 88')
STATUS = bytes.fromhex('aa 55 01 01 00 00 00 00 00 00 07 a1 20 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 c9 88')


def test_config_500k_normal_matches_bench():
    assert ub.config(500000, ub.MODE_NORMAL) == bytes.fromhex(
        '55 aa 01 00 0d 02 00 03 00 77 88 99 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 aa 88')


def test_config_silent_sets_mode_byte():
    assert ub.config(500000, ub.MODE_SILENT)[3] == 0x02


def test_config_rejects_unknown_bitrate():
    with pytest.raises(ValueError):
        ub.config(123456, ub.MODE_NORMAL)


def test_bitrate_table_matches_formula():
    for rate, (tbs1, tbs2, brp) in ub.BITRATES.items():
        assert 36_000_000 // ((brp + 1) * (tbs1 + tbs2 + 3)) == rate


def test_encode_std_matches_bench_loopback():
    assert ub.encode(0x123, bytes.fromhex('1122334455667788')) == bytes.fromhex(
        '55 aa 03 24 60 00 01 00 00 00 08 88 77 66 55 44 33 22 11 00 00 00 00 00 00 00 00 00 f3 88')


def test_encode_ext_and_rtr_flags():
    p = ub.encode(0x18DAF110, bytes(range(1, 9)), ext=True)
    assert p[3:7] == bytes.fromhex('c6 d7 88 85')
    assert ub.encode(0x601, b'', rtr=True, dlc=8)[3:11] == bytes.fromhex('c0 20 00 03 00 00 00 08')


def test_decode_std_frame():
    assert ub.decode(RX_STD_123) == (0x123, False, False, bytes.fromhex('1122334455667788'))


def test_decode_trims_mailbox_leftovers_to_dlc():
    p = wire('aa 55 03 00 00 00 00 00 00 00 00 db 89 8a 90 d4 59 17 d0 00 00 00 03')
    assert ub.decode(p) == (0x000, False, False, b'')
    p = wire('aa 55 03 ff e0 00 00 00 00 00 01 00 00 00 00 00 00 00 a5 00 00 00 02')
    assert ub.decode(p) == (0x7FF, False, False, b'\xa5')


def test_decode_rtr_has_no_data():
    p = wire('aa 55 03 c0 20 00 02 00 00 00 08 88 77 66 55 44 33 22 11 00 00 00 04')
    assert ub.decode(p) == (0x601, False, True, b'')


def test_decode_ext_frame():
    p = wire('aa 55 03 c6 d7 88 84 00 00 00 08 08 07 06 05 04 03 02 01 00 00 00 05')
    assert ub.decode(p) == (0x18DAF110, True, False, bytes(range(1, 9)))


def test_decode_ignores_status_packets():
    assert ub.decode(STATUS) is None


def test_status_bitrate_and_mode():
    assert ub.status(STATUS) == (500000, 0)
    assert ub.status(RX_STD_123) is None


def test_parser_resyncs_on_garbage_and_split_packets():
    p = ub.Parser()
    stream = b'\x00\x88\xaa' + RX_STD_123 + STATUS
    out = p.feed(stream[:20]) + p.feed(stream[20:45]) + p.feed(stream[45:])
    assert out == [RX_STD_123, STATUS]


def test_parser_skips_fake_header_without_tail():
    p = ub.Parser()
    assert p.feed(b'\xaa\x55\x03' + b'\x00' * 10 + RX_STD_123) == [RX_STD_123]


def test_socketcan_frame_roundtrip_with_flags():
    f = ub.pack_frame(0x18DAF110, True, False, b'\x01\x02')
    raw_id, dlc, data = struct.unpack('=IB3x8s', f)
    assert raw_id == 0x18DAF110 | 0x80000000 and dlc == 2 and data[:2] == b'\x01\x02'
    assert ub.unpack_frame(f) == (0x18DAF110, True, False, b'\x01\x02')
    assert ub.unpack_frame(ub.pack_frame(0x601, False, True, b'', dlc=8)) == (0x601, False, True, b'')


def test_to_serial_only_for_allowed_ids():
    f = ub.pack_frame(0x601, False, False, b'\x11')
    assert ub.to_serial(f, allow=set()) is None
    assert ub.to_serial(f, allow={0x7E0}) is None
    assert ub.to_serial(f, allow={0x601}) == ub.encode(0x601, b'\x11')


def test_to_serial_keeps_std_and_ext_ids_apart():
    f = ub.pack_frame(0x601, True, False, b'')
    assert ub.to_serial(f, allow={0x601}) is None
    assert ub.to_serial(f, allow={ub.ext_key(0x601)}) == ub.encode(0x601, b'', ext=True)


def test_parse_allow_list_uses_cansend_length_convention():
    assert ub.parse_allow('') == set()
    assert ub.parse_allow('601,0x7E0, 18DAF110,00000601') == {0x601, 0x7E0, ub.ext_key(0x18DAF110), ub.ext_key(0x601)}


def test_parse_allow_rejects_out_of_range():
    with pytest.raises(ValueError):
        ub.parse_allow('800')


def test_rtr_dlc_survives_serial_to_socketcan():
    p = wire('aa 55 03 c0 20 00 02 00 00 00 08 88 77 66 55 44 33 22 11 00 00 00 04')
    raw_id, dlc, _ = struct.unpack('=IB3x8s', ub.to_socketcan(p))
    assert raw_id == 0x601 | 0x40000000 and dlc == 8


def test_to_socketcan_ignores_status():
    assert ub.to_socketcan(STATUS) is None


def test_pacer_spaces_writes():
    now = [0.0]
    p = ub.Pacer(gap=0.002, clock=lambda: now[0])
    assert p.wait() == 0
    p.sent()
    now[0] = 0.0005
    assert p.wait() == pytest.approx(0.0015)
    now[0] = 0.003
    assert p.wait() == 0
