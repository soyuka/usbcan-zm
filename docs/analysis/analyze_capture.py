#!/usr/bin/env python3
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def counts(values):
    return {str(key): value for key, value in sorted(Counter(values).items())}


def crc8(data, polynomial, orientation):
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            if orientation == 'msb':
                value = ((value << 1) ^ polynomial if value & 0x80 else value << 1) & 255
            elif orientation == 'lsb':
                value = (value >> 1) ^ polynomial if value & 1 else value >> 1
            else:
                raise ValueError('orientation must be msb or lsb')
    return value


def crc8_candidates(packets):
    candidates = []
    for polynomial in range(1, 256):
        for orientation in ('msb', 'lsb'):
            for reverse_output in (False, True):
                constants = set()
                for _, packet in packets:
                    value = crc8(packet[:28], polynomial, orientation)
                    if reverse_output:
                        value = int(f'{value:08b}'[::-1], 2)
                    constants.add(value ^ packet[28])
                    if len(constants) > 1:
                        break
                if len(constants) == 1:
                    candidates.append({'polynomial_hex': hex(polynomial), 'orientation': orientation,
                                       'reverse_output': reverse_output, 'constant': constants.pop()})
    return {'input_offsets': [0, 27], 'packet_length': 28,
            'polynomial_range': [1, 255], 'orientations': ['msb', 'lsb'],
            'output_bit_reversal_tested': [False, True], 'configuration_count': 1020,
            'arbitrary_init_and_xorout': 'For fixed-length messages, any fixed init/xorout changes the init-zero output by a constant.',
            'candidates': candidates,
            'scope_limit': 'Excludes only these fixed CRC-8 constructions over the exact captured bytes 0..27; other byte ranges, transformations, hidden state, or altered fields remain possible.'}


def xor_bytes(data):
    value = 0
    for byte in data:
        value ^= byte
    return value


def progression(entries, start):
    values = [(index, int.from_bytes(packet[start:start + 4], 'big')) for index, packet in entries]
    decreases = []
    for (previous_index, previous), (index, current) in zip(values, values[1:]):
        if current < previous:
            decreases.append({'previous_packet': previous_index, 'packet': index,
                              'previous': previous, 'current': current,
                              'delta_mod32': (current - previous) % (1 << 32)})
    return {'offsets': [start, start + 3], 'endianness': 'big',
            'first': values[0][1] if values else None,
            'last': values[-1][1] if values else None,
            'delta_mod32_counts': counts((b[1] - a[1]) % (1 << 32) for a, b in zip(values, values[1:])),
            'value_minus_expected_sequential_counts': counts(value - (values[0][1] + ordinal) for ordinal, (_, value) in enumerate(values)),
            'decreases_possible_rollovers': decreases,
            'low_byte_rollover_packets': [b[0] for a, b in zip(values, values[1:]) if b[1] % 256 < a[1] % 256]}


def analyze(data):
    packets = [(index // 30, data[index:index + 30]) for index in range(0, len(data) - 29, 30)]
    grouped = defaultdict(list)
    payload_checksums = defaultdict(lambda: defaultdict(list))
    framing_errors = []
    for index, packet in packets:
        grouped[packet[2]].append((index, packet))
        if packet[:2] != b'\xaa\x55' or packet[29] != 0x88:
            framing_errors.append(index)
        payload_checksums[packet[:28]][packet[28]].append(index)
    types = {}
    for kind, entries in sorted(grouped.items()):
        offsets = {str(offset): sorted({packet[offset] for _, packet in entries}) for offset in range(30)}
        types[str(kind)] = {
            'constant_offsets': {offset: values[0] for offset, values in offsets.items() if len(values) == 1},
            'variable_offsets': {offset: values for offset, values in offsets.items() if len(values) > 1},
            'checksum_sum_minus_stored_mod256': counts((sum(packet[:28]) - packet[28]) % 256 for _, packet in entries),
        }
    identifiers = Counter(packet[3:7] for _, packet in grouped[3])
    types.setdefault('3', {})['candidate_identifier_bytes_3_to_6'] = [
        {'hex_bytes': identifier.hex(), 'little_endian_hex': hex(int.from_bytes(identifier, 'little')),
         'big_endian_hex': hex(int.from_bytes(identifier, 'big')), 'count': count}
        for identifier, count in sorted(identifiers.items())
    ]
    matches = Counter()
    no_match = []
    ambiguous = []
    boundary = []
    inferred_progression = []
    for index, packet in grouped[3]:
        counter = int.from_bytes(packet[19:23], 'big')
        candidates = []
        for adjustment in range(3):
            before = (counter - adjustment) % (1 << 32)
            candidate_sum = sum(packet[:28]) - sum(packet[19:23]) + sum(before.to_bytes(4, 'big'))
            if candidate_sum % 256 == packet[28]:
                candidates.append(adjustment)
        if not candidates:
            no_match.append({'packet': index, 'counter': counter,
                             'sum_minus_stored_mod256': (sum(packet[:28]) - packet[28]) % 256})
        elif len(candidates) > 1:
            ambiguous.append({'packet': index, 'adjustments': candidates})
        else:
            adjustment = candidates[0]
            matches[adjustment] += 1
            if (counter - adjustment) // 256 != counter // 256:
                boundary.append(index)
            inferred = bytearray(packet)
            inferred[19:23] = ((counter - adjustment) % (1 << 32)).to_bytes(4, 'big')
            inferred_progression.append((index, bytes(inferred)))
    latest_type3 = None
    alignment = Counter()
    for _, packet in packets:
        if packet[2] == 3:
            latest_type3 = int.from_bytes(packet[19:23], 'big')
        elif packet[2] == 2 and latest_type3 is not None:
            alignment[(int.from_bytes(packet[3:7], 'big') - latest_type3) % (1 << 32)] += 1
    return {
        'byte_count': len(data), 'packet_size': 30, 'packet_count': len(packets),
        'trailing_bytes_hex': data[len(packets) * 30:].hex(),
        'offset_convention': 'zero based, inclusive offset ranges',
        'type_counts': counts(packet[2] for _, packet in packets),
        'framing_errors': framing_errors,
        'checksum_sum_minus_stored_mod256': counts((sum(packet[:28]) - packet[28]) % 256 for _, packet in packets),
        'types': types,
        'xor_checksum': {'input_offsets': [0, 27],
                         'match_count': sum(xor_bytes(packet[:28]) == packet[28] for _, packet in packets),
                         'output_xor_stored_counts': counts(xor_bytes(packet[:28]) ^ packet[28] for _, packet in packets)},
        'internal_marker_occurrences_offsets_2_to_28': {
            marker.hex(): sum(packet[2:29].count(marker) for _, packet in packets)
            for marker in (b'\xaa', b'\x55', b'\x88', b'\xaa\x55')},
        'type3_observed_counter': progression(grouped[3], 19),
        'type2_candidate_counter': progression(grouped[2], 3),
        'type2_minus_latest_preceding_type3_counter_mod32': counts(alignment.elements()),
        'type3_counter_before_checksum': {
            'hypothesis': 'Replace bytes 19..22 with observed counter minus k modulo 2^32; test additive sum of bytes 0..27 modulo 256.',
            'tested_k': [0, 1, 2], 'unique_adjustment_counts': counts(matches.elements()),
            'no_matching_adjustment_packets': no_match,
            'ambiguous_adjustment_packets': ambiguous,
            'byte_boundary_crossing_packets': boundary,
            'inferred_counter_progression': progression(inferred_progression, 19)},
        'same_payload_different_checksum': [
            {'payload_hex': payload.hex(), 'checksum_packets': {str(checksum): indexes for checksum, indexes in sorted(checksums.items())}}
            for payload, checksums in payload_checksums.items() if len(checksums) > 1],
        'interpretation_limit': 'Candidate field meanings and checksum timing remain hypotheses; capture correlation alone does not identify the protocol algorithm.',
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('capture', nargs='?', type=Path, default=Path('capture.bin'))
    args = parser.parse_args()
    data = args.capture.read_bytes()
    before = hashlib.sha256(data).hexdigest()
    result = analyze(data)
    packets = [(index // 30, data[index:index + 30]) for index in range(0, len(data) - 29, 30)]
    result['crc8_fixed_length_search'] = crc8_candidates(packets)
    result['crc8_type3_fixed_length_search'] = crc8_candidates([(index, packet) for index, packet in packets if packet[2] == 3])
    after = hashlib.sha256(args.capture.read_bytes()).hexdigest()
    result['sha256_before'] = before
    result['sha256_after'] = after
    result['capture_unchanged'] = before == after
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
