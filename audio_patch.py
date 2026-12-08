"""Self-contained stdlib patcher for six normal EGO 10312 FMOD samples.

Shares only six encoded FADPCM replacements and identity contracts. It rebuilds
the recipient's own bank, preserving all other encoded samples. No encoder,
manager, character skin package, UnityPy, network or live installation is used.
Public API: patch_bank_pair(assets_bytes, metadata_bytes, payload_directory)
returns (new_assets_bytes, new_metadata_bytes, verification_report).
Backups, atomic installation and game-process checks belong to the caller.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct

TARGETS = set(['battle_break_10312_1', 'battle_break_hysteric_10312_1', 'battle_clear_10312_1', 'battle_clear_ex_10312_1', 'battle_dead_10312_1', 'battle_dead_hysteric_10312_1', 'battle_defeat_10312_1', 'battle_endcommand_10312_1', 'battle_endcommand_hysteric_10312_1', 'battle_enemy_break_10312_1', 'battle_enemy_break_hysteric_10312_1', 'battle_kill_10312_1', 'battle_kill_hysteric_10312_1-01', 'battle_s2_10312_1_1', 'battle_s2_10312_1_1-01', 'battle_s2_10312_1_1-02', 'battle_s2_10312_1_1-03', 'battle_s2_10312_1_1-04', 'battle_s2_10312_1_1-05', 'battle_s2_10312_1_1-06', 'battle_s2_10312_1_2', 'battle_s2_10312_1_2-01', 'battle_s2_10312_1_2-02', 'battle_s2_10312_1_3', 'battle_s2_10312_1_3-01', 'battle_s2_10312_1_3-02', 'battle_s2_hysteric_10312_1_1', 'battle_s2_hysteric_10312_1_1-01', 'battle_s2_hysteric_10312_1_1-02', 'battle_s2_hysteric_10312_1_1-03', 'battle_s2_hysteric_10312_1_1-04', 'battle_s2_hysteric_10312_1_1-05', 'battle_s2_hysteric_10312_1_2', 'battle_s2_hysteric_10312_1_2-01', 'battle_s3_10312_1_1', 'battle_s3_10312_1_1-01', 'battle_s3_10312_1_1-02', 'battle_s3_10312_1_1-03', 'battle_s3_10312_1_1-04', 'battle_s3_10312_1_2', 'battle_s3_10312_1_2-01', 'battle_s3_10312_1_2-03', 'battle_s3_10312_1_2-04', 'battle_s3_10312_1_3', 'battle_s3_10312_1_3-01', 'battle_s3_10312_1_3-02', 'battle_s3_10312_1_4-01', 'battle_s3_10312_1_4-02', 'battle_s3_hysteric_10312_1_1', 'battle_s3_hysteric_10312_1_1-01', 'battle_s3_hysteric_10312_1_1-02', 'battle_s3_hysteric_10312_1_1-03', 'battle_s3_hysteric_10312_1_2', 'battle_s3_hysteric_10312_1_2-01', 'battle_s3_hysteric_10312_1_2-02', 'battle_s3_hysteric_10312_1_2-03', 'battle_s3_hysteric_10312_1_3', 'battle_s3_hysteric_10312_1_3-01', 'battle_s3_hysteric_10312_1_3-02', 'battle_s3_hysteric_10312_1_4', 'battle_s3_hysteric_10312_1_4-01', 'battle_select_10312_1', 'battle_select_hysteric_10312_1', 'battleentry_10312_1', 'become_hysterical_10312_1', 'came_out_of_hysterical_10312_1', 'choice_fail_n_10312_1', 'choice_success_p_10312_2', 'formation_10312_1', 'gacksung_10312_1', 'get_10312_1', 'lobby_morning_10312_1', 'lobby_night_10312_1', 'lobby_noon_10312_1', 'neglect_10312_1', 'smalltalk_10312_1', 'smalltalk_10312_2', 'smalltalk_10312_3', 'smalltalk_10312_4', 'smalltalk_10312_5'])
OFFSET_MASK = 0xfffffff << 6
FORMAT = 'megumin-10312-80-fadpcm-v1'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(value, message):
    if not value:
        raise ValueError('Unsupported/invalid audio bank: ' + message)


@dataclass
class Chunk:
    tag: bytes
    body: int
    size: int
    path: str
    parent: object = None
    children: object = None


def riff(data):
    require(data[:4] == b'RIFF' and data[8:12] == b'FEV ', 'expected RIFF FEV bank')
    require(len(data) >= 12 and struct.unpack_from('<I', data, 4)[0] == len(data) - 8, 'RIFF length')
    leaves = []
    def walk(start, end, path='', parent=None):
        nodes = []; pos = start
        while pos < end:
            require(pos + 8 <= end, 'truncated chunk header')
            tag = data[pos:pos+4]; size = struct.unpack_from('<I', data, pos+4)[0]
            body = pos + 8; stop = body + size
            require(stop <= end, 'chunk length beyond container')
            node = Chunk(tag, body, size, path + '/' + tag.decode('ascii', 'replace'), parent)
            if tag == b'LIST':
                require(size >= 4, 'empty LIST')
                node.path = path + '/' + data[body:body+4].decode('ascii', 'replace')
                node.children = walk(body+4, stop, node.path, node)
            else:
                leaves.append(node)
            nodes.append(node); pos = stop + (size & 1)
        require(pos == end, 'chunk padding length')
        return nodes
    return walk(12, len(data)), leaves


def only(nodes, path):
    matches = [node for node in nodes if node.path == path]
    require(len(matches) == 1, 'expected one ' + path)
    return matches[0]


def body(data, node):
    return data[node.body:node.body+node.size]


@dataclass
class Sample:
    index: int
    name: str
    header: int
    chunks: bytes
    encoded: bytes
    frequency: int
    channels: int
    frames: int


def parse_fsb(data):
    require(len(data) >= 60 and data[:4] == b'FSB5', 'FSB5 magic')
    version, count, hlen, nlen, dlen, mode = struct.unpack_from('<6I', data, 4)
    require(version == 1 and mode == 16 and count == 452, 'native version/count/FADPCM codec')
    require(60 + hlen + nlen + dlen == len(data), 'FSB5 lengths')
    require(nlen >= count * 4, 'FSB name table size')
    names = data[60+hlen:60+hlen+nlen]; audio_start = 60 + hlen + nlen
    pos = 60; samples = []; offsets = []
    freq_table = [0, 8000, 11000, 11025, 16000, 22050, 24000, 32000, 44100, 48000, 96000]
    for index in range(count):
        require(pos + 8 <= 60+hlen, 'sample header')
        raw = struct.unpack_from('<Q', data, pos)[0]; pos += 8
        more = raw & 1; begin = pos; chunks = []; channels = 2 if raw & 32 else 1
        freq_index = (raw >> 1) & 15
        require(freq_index < len(freq_table), 'frequency enum')
        frequency = freq_table[freq_index]
        while more:
            require(pos+4 <= 60+hlen, 'sample extension header')
            extension = struct.unpack_from('<I', data, pos)[0]; pos += 4
            more = extension & 1; size = (extension >> 1) & 0xffffff; kind = extension >> 25
            require(pos+size <= 60+hlen, 'sample extension payload')
            value = data[pos:pos+size]; pos += size; chunks.append((kind, value))
            if kind == 1:
                require(size == 1, 'channel extension size'); channels = value[0]
            if kind == 2:
                require(size == 4, 'frequency extension size'); frequency = struct.unpack('<I', value)[0]
        require(channels in (1, 2) and 8000 <= frequency <= 192000, 'unsupported sample channel/rate')
        name_offset = struct.unpack_from('<I', names, index*4)[0]
        require(count*4 <= name_offset < len(names), 'sample name offset')
        name_end = names.find(b'\0', name_offset)
        require(name_end >= 0, 'sample name terminator')
        name = names[name_offset:name_end].decode('utf-8')
        frames = (raw >> 34) & 0x3fffffff; offset = ((raw >> 6) & 0xfffffff) * 16
        length = ((frames + 255) // 256) * 140 * channels
        require(frames > 0 and offset + length <= dlen, 'encoded FADPCM bounds')
        require(not offsets or offset >= offsets[-1][1], 'overlapping sample data')
        offsets.append((offset, offset+length))
        samples.append(Sample(index, name, raw & ~OFFSET_MASK, data[begin:pos],
                              data[audio_start+offset:audio_start+offset+length], frequency, channels, frames))
    require(pos == 60+hlen and len({s.name for s in samples}) == count, 'sample header/name uniqueness')
    return {'header': data[:60], 'names': names, 'samples': samples}


def rebuild_fsb(parsed, replacements):
    headers = bytearray(); audio = bytearray()
    for original in parsed['samples']:
        sample = replacements.get(original.name, original)
        require(len(audio) % 32 == 0 and len(audio)//16 <= 0xfffffff, 'FSB data offset range')
        headers.extend(struct.pack('<Q', sample.header | ((len(audio)//16) << 6)))
        headers.extend(sample.chunks); audio.extend(sample.encoded)
        audio.extend(bytes((-len(audio)) % 32))
    header = bytearray(parsed['header'])
    struct.pack_into('<III', header, 12, len(headers), len(parsed['names']), len(audio))
    return bytes(header) + bytes(headers) + parsed['names'] + bytes(audio)


def assets_layout(data):
    top, leaves = riff(data)
    require([n.tag for n in top] == [b'FMT ', b'LIST', b'SND ', b'SND '], 'native asset bank chunk layout')
    sound_nodes = [node for node in top if node.tag == b'SND ']
    sound_parts = []
    for node in sound_nodes:
        value = body(data, node); offset = value.find(b'FSB5', 0, 64)
        require(offset in (16, 24), 'sound-group prefix layout')
        sound_parts.append((value[:offset], value[offset:]))
    sndh = only(leaves, '/PROJ/SNDH')
    require(sndh.size == 20, 'native two-group sound table')
    values = struct.unpack('<5I', body(data, sndh))
    require(values[0] == 0x00080005, 'sound table format')
    for i, (prefix, fsb) in enumerate(sound_parts):
        require(values[1+i*2] == sound_nodes[i].body+len(prefix) and values[2+i*2] == len(fsb), 'sound-table offset or size')
    return top, leaves, sound_parts, parse_fsb(sound_parts[0][1])


def wav_entries(data, leaves):
    result = {}
    for node in leaves:
        if node.path != '/PROJ/WAVS/WAV ': continue
        require(node.size == 30, 'native WAV reference record size')
        value = body(data, node); guid = value[:16].hex()
        require(guid not in result, 'duplicate WAV GUID')
        result[guid] = {'node': node, 'group': struct.unpack_from('<H', value, 20)[0],
                        'index': struct.unpack_from('<I', value, 22)[0], 'value': value}
    require(len(result) == 460, 'native WAV reference count')
    return result


def target_records(meta, leaves, identity):
    event = bytes.fromhex(identity['event_guid']); timeline = bytes.fromhex(identity['timeline_guid'])
    instance = bytes.fromhex(identity['inst_guid']); wav = bytes.fromhex(identity['wav_guid'])
    ev = [n for n in leaves if n.path == '/PROJ/EVTS/EVNT/EVTB' and body(meta, n)[:16] == event]
    wa = [n for n in leaves if n.path == '/PROJ/WAIS/WAIT/WAIB' and body(meta, n)[16:32] == wav]
    tl = [n for n in leaves if n.path == '/PROJ/TLNS/TMLN/TLNB' and body(meta, n)[:16] == timeline]
    require(len(ev) == len(wa) == len(tl) == 1, 'target event/WAV/timeline unique identity')
    require(sum(n.path == '/PROJ/EVTS/EVNT/EVTB' and body(meta, n)[32:48] == timeline for n in leaves) == 1,
            'target timeline is shared by another event')
    require(sum(n.path == '/PROJ/WAIS/WAIT/WAIB' and body(meta, n)[:16] == instance for n in leaves) == 1,
            'target instrument has multiple WAV bindings')
    require(body(meta, ev[0])[32:48] == timeline, 'event-to-timeline binding')
    require(body(meta, wa[0]) == instance+wav, 'unique unsliced target instrument binding')
    inst = [n for n in wa[0].parent.children if n.tag == b'INST']
    require(len(inst) == 1 and inst[0].size == 130 and body(meta, inst[0])[:16] == timeline, 'instrument-to-timeline structure')
    value = body(meta, tl[0])
    require(len(value) == 52 and value[22:38] == instance and struct.unpack_from('<I', value, 38)[0] == 0, 'single zero-offset target timeline')
    # The same instrument cannot be triggered by another event timeline.
    uses = 0
    for node in leaves:
        if node.path != '/PROJ/TLNS/TMLN/TLNB': continue
        val = body(meta, node)
        require(len(val) >= 28 and (len(val)-28) % 24 == 0, 'timeline item layout')
        uses += sum(val[22+i*24:38+i*24] == instance for i in range((len(val)-28)//24))
    require(uses == 1, 'target instrument is shared by another timeline')
    normalized = bytearray(value); normalized[42:46] = bytes(4)
    contract = {'event_body_sha256': digest(body(meta, ev[0])),
                'instrument_body_sha256': digest(body(meta, inst[0])),
                'timeline_without_length_sha256': digest(normalized)}
    return tl[0].body+42, contract


def load_payload(directory):
    directory = Path(directory).resolve(strict=True)
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    require(manifest['format'] == FORMAT and manifest['target_ego'] == 10312, 'payload format')
    require(len(manifest['samples']) == len(TARGETS) and {r['name'] for r in manifest['samples']} == TARGETS, 'exact six normal targets')
    samples = {}
    for row in manifest['samples']:
        require(row['file'] == row['name']+'.fadpcm', 'payload path')
        encoded = (directory/row['file']).read_bytes()
        require(digest(encoded) == row['encoded_sha256'], 'payload encoded hash')
        raw = int(row['header_without_offset_hex'], 16); chunks = bytes.fromhex(row['header_chunks_hex'])
        require(raw & OFFSET_MASK == 0 and row['channels'] == 1 and row['frequency'] == 48000, 'replacement PCM/offset contract')
        require(0 < raw < (1 << 64) and (raw & 63) == 1 and len(chunks) == 16
                and chunks[:8] == struct.pack('<II', 0x04000009, 48000)
                and chunks[8:12] == struct.pack('<I', 0x1a000008), 'replacement native mono/rate header')
        require((raw >> 34) & 0x3fffffff == row['frames'] and len(encoded) == ((row['frames']+255)//256)*140, 'replacement encoded length')
        require(0 < row['new_timeline_ticks'] < (1 << 32), 'replacement duration')
        samples[row['name']] = Sample(-1, row['name'], raw, chunks, encoded, 48000, 1, row['frames'])
    return manifest, samples


def patch_bank_pair(assets_bytes, metadata_bytes, payload_directory):
    """Return patched bytes/report; no file writes and no recipient baseline hash."""
    manifest, replacements = load_payload(payload_directory)
    top, leaves, sounds, parsed = assets_layout(assets_bytes)
    _, meta_leaves = riff(metadata_bytes)
    require(digest(b'\0'.join(sorted(s.name.encode() for s in parsed['samples']))) == manifest['sample_names_set_sha256'], 'native sample identity set changed')
    require(digest(body(assets_bytes, only(leaves, '/FMT '))) == manifest['asset_format_sha256'], 'asset bank format version')
    require(digest(body(metadata_bytes, only(meta_leaves, '/FMT '))) == manifest['metadata_format_sha256'], 'metadata bank format version')
    require(digest(body(assets_bytes, only(leaves, '/PROJ/BNKI'))) == manifest['asset_bank_identity_sha256'], 'asset bank identity')
    require(digest(body(metadata_bytes, only(meta_leaves, '/PROJ/BNKI'))) == manifest['metadata_bank_identity_sha256'], 'metadata bank identity')
    names = {sample.name: sample for sample in parsed['samples']}; wavs = wav_entries(assets_bytes, leaves)
    new_metadata = bytearray(metadata_bytes); assets_prefix = bytearray(assets_bytes[:top[2].body-8])
    allowed_meta = set(); allowed_assets_prefix = set(); bindings = []
    for row in manifest['samples']:
        require(row['name'] in names and row['wav_guid'] in wavs, 'target sample/WAV reference missing')
        entry = wavs[row['wav_guid']]; sample = names[row['name']]
        require(entry['group'] == 0 and 0 <= entry['index'] < 452, 'target WAV sound-group/index')
        require(parsed['samples'][entry['index']].name == row['name'], 'recipient WAV index points to a different sample')
        require(sum(e['group'] == 0 and e['index'] == sample.index for e in wavs.values()) == 1, 'target sample shared by another WAV GUID')
        normalized = bytearray(entry['value']); normalized[22:26] = bytes(4)
        require(digest(normalized) == row['wav_record_without_index_sha256'], 'native target WAV record changed')
        offset, contract = target_records(metadata_bytes, meta_leaves, row)
        require(contract == row['metadata_contract'], 'native target event structure changed')
        struct.pack_into('<I', new_metadata, offset, row['new_timeline_ticks'])
        allowed_meta.update(range(offset, offset+4))
        # Preserve recipient ordering; recompute by name, never transplant donor index.
        index_offset = entry['node'].body+22
        struct.pack_into('<I', assets_prefix, index_offset, sample.index)
        allowed_assets_prefix.update(range(index_offset, index_offset+4))
        bindings.append({'sample': row['name'], 'recipient_sample_index': sample.index,
                         'old_duration_ticks': struct.unpack_from('<I', metadata_bytes, offset)[0],
                         'new_duration_ticks': row['new_timeline_ticks']})
    fsb = rebuild_fsb(parsed, replacements)
    out = assets_prefix
    table_values = [0x00080005]
    for i, (prefix, original_fsb) in enumerate(sounds):
        payload = fsb if i == 0 else original_fsb
        snd_body = prefix + payload
        table_values.extend((len(out)+8+len(prefix), len(payload)))
        out.extend(b'SND '+struct.pack('<I', len(snd_body))+snd_body+bytes(len(snd_body)&1))
    sndh = only(leaves, '/PROJ/SNDH')
    struct.pack_into('<5I', out, sndh.body, *table_values)
    allowed_assets_prefix.update(range(sndh.body, sndh.body+20))
    struct.pack_into('<I', out, 4, len(out)-8); allowed_assets_prefix.update(range(4, 8))
    new_assets = bytes(out); new_metadata = bytes(new_metadata)
    _, after_leaves, after_sounds, after = assets_layout(new_assets)
    require(after['names'] == parsed['names'] and after_sounds[1] == sounds[1], 'untouched names/second sound group changed')
    unchanged = 0; selected = 0
    for old, new in zip(parsed['samples'], after['samples']):
        require((old.index, old.name) == (new.index, new.name), 'sample order changed')
        expected = replacements.get(old.name, old)
        require((new.header, new.chunks, new.encoded) == (expected.header, expected.chunks, expected.encoded), 'unexpected sample data/header change: '+old.name)
        require((new.frequency, new.channels, new.frames) == (expected.frequency, expected.channels, expected.frames),
                'unexpected decoded sample format: '+old.name)
        if old.name in replacements: selected += 1
        else: unchanged += 1
    require(selected == len(TARGETS) and unchanged == 452-len(TARGETS), 'replacement/isolation count')
    meta_diff = [i for i, (a,b) in enumerate(zip(metadata_bytes, new_metadata)) if a != b]
    require(len(metadata_bytes) == len(new_metadata) and set(meta_diff) <= allowed_meta, 'non-target metadata changed')
    prefix_end = top[2].body-8
    prefix_diff = [i for i in range(prefix_end) if assets_bytes[i] != new_assets[i]]
    require(set(prefix_diff) <= allowed_assets_prefix, 'non-offset assets metadata changed')
    report = {'passed': True, 'target_ego': 10312, 'selected_samples': len(TARGETS), 'unchanged_non_target_samples': 452-len(TARGETS),
              'all_non_target_encoded_samples_and_headers_unchanged': True, 'second_sound_group_byte_identical': True,
              'non_target_event_metadata_byte_identical': True, 'sample_order_preserved': True,
              'target_subsound_indices_resolved_from_recipient_names': True,
              'metadata_changed_bytes': len(meta_diff), 'asset_prefix_changed_bytes': len(prefix_diff),
              'input_bank_sha256': {'assets': digest(assets_bytes), 'metadata': digest(metadata_bytes)},
              'staged_bank_sha256': {'Voice_Default_S6_3.assets.bank': digest(new_assets), 'Voice_Default_S6_3.bank': digest(new_metadata)},
              'bindings': bindings, 'no_live_writes': True, 'stdlib_only': True,
              'runtime_decoder_test_performed_by_this_function': False,
              'note': 'The six payloads were already FMOD-decoded during authoring. This recipient patch performs structural and exact-byte checks, not game playback.'}
    return new_assets, new_metadata, report


def export_payload(assets_path, metadata_path, inventory_path, output):
    """Authoring-only export; source banks remain outside the shareable payload."""
    output = Path(output)
    require(not output.exists(), 'refuse overwrite payload directory')
    assets = Path(assets_path).read_bytes(); metadata = Path(metadata_path).read_bytes()
    _, leaves, _, parsed = assets_layout(assets); _, meta_leaves = riff(metadata)
    identities = json.loads(Path(inventory_path).read_text(encoding='utf-8'))['target_events']
    identities = {row['sub_name']: row for row in identities if row['sub_name'] in TARGETS}
    require(set(identities) == TARGETS, 'authoring inventory six targets')
    wavs = wav_entries(assets, leaves); rows = []; data_files = {}
    for sample in parsed['samples']:
        if sample.name not in TARGETS: continue
        identity = identities[sample.name]
        offset, contract = target_records(metadata, meta_leaves, identity)
        entry = wavs[identity['wav_guid']]; normalized = bytearray(entry['value']); normalized[22:26] = bytes(4)
        row = {key: identity[key] for key in ('event_guid','timeline_guid','inst_guid','wav_guid')}
        row.update(name=sample.name, file=sample.name+'.fadpcm', frequency=sample.frequency, channels=sample.channels,
                   frames=sample.frames, header_without_offset_hex=f'{sample.header:016x}', header_chunks_hex=sample.chunks.hex(),
                   encoded_bytes=len(sample.encoded), encoded_sha256=digest(sample.encoded),
                   new_timeline_ticks=struct.unpack_from('<I', metadata, offset)[0], metadata_contract=contract,
                   wav_record_without_index_sha256=digest(normalized))
        rows.append(row); data_files[row['file']] = sample.encoded
    manifest = {'format': FORMAT, 'target_ego': 10312, 'bank_stem': 'Voice_Default_S6_3',
                'sample_names_set_sha256': digest(b'\0'.join(sorted(s.name.encode() for s in parsed['samples']))),
                'asset_format_sha256': digest(body(assets, only(leaves, '/FMT '))),
                'metadata_format_sha256': digest(body(metadata, only(meta_leaves, '/FMT '))),
                'asset_bank_identity_sha256': digest(body(assets, only(leaves, '/PROJ/BNKI'))),
                'metadata_bank_identity_sha256': digest(body(metadata, only(meta_leaves, '/PROJ/BNKI'))),
                'samples': sorted(rows, key=lambda row: row['name']),
                'contains_complete_game_bank': False, 'recipient_baseline_file_hash_required': False,
                'voice_source': {'url': 'https://www.bilibili.com/video/av80439211/?p=2',
                                 'source_sha256': '8f1f6ca33485a604b0e63c4c257ec5d26f6f771620aad26f9d2de4b866755f4e',
                                 'retained_original_interval_seconds': [10.0,45.65],
                                 'gain_db': 17.400622359910113, 'speech_rate_changed': False,
                                 'impact': 'Independent seeded non-speech synthesized impact at Timeline 43.8 seconds; no previous recording mixed.'}}
    output.mkdir(parents=True)
    for name, data in data_files.items(): (output/name).write_bytes(data)
    (output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    export = sub.add_parser('export')
    export.add_argument('--assets', type=Path, required=True); export.add_argument('--metadata', type=Path, required=True)
    export.add_argument('--inventory', type=Path, required=True); export.add_argument('--output', type=Path, required=True)
    patch = sub.add_parser('stage')
    patch.add_argument('--assets', type=Path, required=True); patch.add_argument('--metadata', type=Path, required=True)
    patch.add_argument('--payload', type=Path, required=True); patch.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'export':
        result = export_payload(args.assets, args.metadata, args.inventory, args.output)
        print(json.dumps({'samples': len(result['samples']), 'payload_directory': str(args.output)})); return
    require(not args.output.exists(), 'stage output directory must be new')
    assets, metadata, report = patch_bank_pair(args.assets.read_bytes(), args.metadata.read_bytes(), args.payload)
    args.output.mkdir(parents=True)
    (args.output/'Voice_Default_S6_3.assets.bank').write_bytes(assets)
    (args.output/'Voice_Default_S6_3.bank').write_bytes(metadata)
    (args.output/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__': main()
