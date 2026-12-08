"""Hash-locked BSDIFF40 delta decoding using Python's standard library only.

Container v1: 8-byte MGMDEL1 NUL magic, uint32-LE JSON-header length, canonical
UTF-8 JSON header, then the exact BSDIFF40 payload. This module is filesystem-
agnostic: callers must stage, verify, back up, and install returned bytes.

The decoder is an independent implementation of the BSDIFF40 file format.
The build-time encoder is bsdiff4; it is not required or imported here.
"""
import bz2
import hashlib
import json
import struct

MAGIC = b'MGMDEL1\0'
FORMAT = 'megumin-bsdiff40-v1'
MAX_HEADER_SIZE = 4096
MAX_CONTROL_SIZE = 16 * 1024 * 1024
MAX_TARGET_SIZE = 512 * 1024 * 1024
_KEYS = {'format', 'source_size', 'target_size', 'source_sha256',
         'target_sha256', 'payload_size', 'payload_sha256'}


class DeltaError(ValueError):
    """Invalid delta, wrong source, or failed reconstruction validation."""


def _require(ok, message):
    if not ok:
        raise DeltaError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Duplicate JSON header field')
        result[key] = value
    return result


def inspect_delta(patch: bytes) -> dict:
    """Validate the container/payload hash and return a copy of its header."""
    _require(isinstance(patch, bytes), 'Patch must be bytes')
    _require(len(patch) >= 12 and patch[:8] == MAGIC, 'Invalid delta magic/header')
    size = struct.unpack_from('<I', patch, 8)[0]
    _require(0 < size <= MAX_HEADER_SIZE and len(patch) >= 12 + size, 'Truncated or oversized delta header')
    try:
        header = json.loads(patch[12:12+size].decode('utf-8'), object_pairs_hook=_unique_object)
    except (UnicodeError, json.JSONDecodeError, TypeError) as exc:
        raise DeltaError('Invalid delta JSON header') from exc
    _require(isinstance(header, dict) and set(header) == _KEYS, 'Unexpected delta header fields')
    _require(header['format'] == FORMAT, 'Unsupported delta format')
    for key in ('source_size', 'target_size', 'payload_size'):
        _require(type(header[key]) is int and 0 <= header[key] <= 2**63-1, 'Invalid delta length')
    for key in ('source_sha256', 'target_sha256', 'payload_sha256'):
        value = header[key]
        _require(isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value), 'Invalid SHA-256 field')
    _require(len(patch) == 12 + size + header['payload_size'], 'Truncated delta or trailing data')
    _require(_sha(patch[12+size:]) == header['payload_sha256'], 'BSDIFF payload SHA-256 mismatch')
    return dict(header)


def wrap_bsdiff(source: bytes, target: bytes, payload: bytes) -> bytes:
    """Build-time helper; the caller supplies an independently generated diff."""
    _require(payload[:8] == b'BSDIFF40', 'Not a BSDIFF40 payload')
    header = {'format': FORMAT, 'source_size': len(source), 'target_size': len(target),
              'source_sha256': _sha(source), 'target_sha256': _sha(target),
              'payload_size': len(payload), 'payload_sha256': _sha(payload)}
    encoded = json.dumps(header, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return MAGIC + struct.pack('<I', len(encoded)) + encoded + payload


def _signed64(data, offset):
    # BSDIFF uses little-endian sign-magnitude, not two's complement.
    word = int.from_bytes(data[offset:offset+8], 'little')
    magnitude = word & ((1 << 63)-1)
    _require(not (word >> 63 and magnitude == 0), 'Noncanonical negative zero')
    return -magnitude if word >> 63 else magnitude


def _inflate(data, limit, label):
    _require(limit >= 0, 'Invalid block output limit')
    decoder = bz2.BZ2Decompressor()
    try:
        result = decoder.decompress(data, max_length=limit+1)
    except (OSError, EOFError, ValueError) as exc:
        raise DeltaError('Invalid bzip2 ' + label + ' block') from exc
    _require(len(result) <= limit, 'Oversized ' + label + ' block')
    _require(decoder.eof, 'Truncated bzip2 ' + label + ' block')
    _require(not decoder.unused_data, 'Trailing bzip2 ' + label + ' data')
    return result


def _blocks(patch, header, max_target_size):
    _require(type(max_target_size) is int and max_target_size >= 0, 'Invalid target-size limit')
    _require(header['target_size'] <= max_target_size, 'Target exceeds allowed size')
    header_size = struct.unpack_from('<I', patch, 8)[0]
    payload = patch[12+header_size:]
    _require(len(payload) >= 32 and payload[:8] == b'BSDIFF40', 'Invalid BSDIFF40 header')
    ctrl_size, diff_size, new_size = (_signed64(payload, off) for off in (8,16,24))
    _require(ctrl_size >= 0 and diff_size >= 0 and new_size == header['target_size'], 'BSDIFF length mismatch')
    _require(32+ctrl_size+diff_size <= len(payload), 'Truncated BSDIFF blocks')
    control = _inflate(payload[32:32+ctrl_size], MAX_CONTROL_SIZE, 'control')
    difference = _inflate(payload[32+ctrl_size:32+ctrl_size+diff_size], new_size, 'difference')
    literals = _inflate(payload[32+ctrl_size+diff_size:], new_size, 'literal')
    _require(len(control) % 24 == 0, 'Invalid control triple size')
    _require(len(difference) + len(literals) == new_size, 'Decompressed block lengths do not cover target')
    return control, difference, literals


def delta_statistics(patch: bytes, *, max_target_size=MAX_TARGET_SIZE) -> dict:
    """Build/audit helper; counts reused/modified source bytes and new literals."""
    header = inspect_delta(patch)
    control, difference, literals = _blocks(patch, header, max_target_size)
    return {'control_triples': len(control)//24, 'source_referenced_bytes': len(difference),
            'source_bytes_preserved_exactly': difference.count(0),
            'modified_source_bytes': len(difference)-difference.count(0),
            'literal_bytes': len(literals), 'target_size': header['target_size'],
            'container_size': len(patch), 'compressed_bsdiff_size': header['payload_size']}


def apply_delta(old: bytes, patch: bytes, *, max_target_size=MAX_TARGET_SIZE) -> bytes:
    """Reconstruct bytes or raise DeltaError; no paths, writes, or dependencies."""
    _require(isinstance(old, bytes), 'Source must be bytes')
    header = inspect_delta(patch)
    _require(len(old) == header['source_size'], 'Source length mismatch')
    _require(_sha(old) == header['source_sha256'], 'Source SHA-256 mismatch')
    control, difference, literals = _blocks(patch, header, max_target_size)
    result = bytearray(header['target_size'])
    old_pos = new_pos = diff_pos = literal_pos = 0
    for offset in range(0, len(control), 24):
        x, y, z = (_signed64(control, offset+i) for i in (0,8,16))
        _require(x >= 0 and y >= 0 and (x or y or z), 'Invalid/no-op control triple')
        _require(0 <= old_pos <= len(old) and old_pos+x <= len(old), 'Source copy range out of bounds')
        _require(new_pos+x+y <= len(result), 'Target write range out of bounds')
        _require(diff_pos+x <= len(difference) and literal_pos+y <= len(literals), 'Control exceeds block data')
        if x:
            d = difference[diff_pos:diff_pos+x]
            original = old[old_pos:old_pos+x]
            if d.count(0) == x:
                result[new_pos:new_pos+x] = original
            else:
                result[new_pos:new_pos+x] = bytes((a+b) & 255 for a,b in zip(original,d))
        new_pos += x; old_pos += x; diff_pos += x
        result[new_pos:new_pos+y] = literals[literal_pos:literal_pos+y]
        new_pos += y; literal_pos += y; old_pos += z
    _require(new_pos == len(result) and diff_pos == len(difference) and literal_pos == len(literals), 'Unused data or incomplete target')
    _require(_sha(result) == header['target_sha256'], 'Reconstructed target SHA-256 mismatch')
    return bytes(result)
