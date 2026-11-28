"""PC-98 opening test patch: append records, preserving original code addresses."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

from .align_openings import BASE, NAMES, ROOT, TABLE
from .parse_control_flow import analyze, save, word
from .probe_choices import scan

LIMIT = 0x8000  # Next engine resource buffer begins script segment +0800h.
FONT = ROOT / 'yuwaku.bmp'
BACKUP = BASE / 'runtime_backup_opening_v1'
PATCH_NAMES = NAMES + ('N_START.BIN', 'N_LOAD_.BIN')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode_text(text, inverse):
    result = bytearray()
    for character in text:
        if character == '\u3000':
            result.extend(b'\x81\x40')  # Actual fullwidth blank, table uses "_".
        elif character == '\uFF36':
            result.extend(b'V')  # Explicit fullwidth Latin V -> ASCII V policy.
        elif character == '~':
            result.extend(bytes.fromhex(inverse['~']))  # PC-98 ASCII path shows an overline.
        elif 0x20 <= ord(character) <= 0x7E:
            result.append(ord(character))
        elif character in inverse:
            result.extend(bytes.fromhex(inverse[character]))
        else:
            raise ValueError(f'Unsupported character U+{ord(character):04X}')
    return bytes(result)


def append_displays(output, segments, continuation):
    start = len(output)
    records = []
    for index, raw in enumerate(segments):
        if b'\0' in raw:
            raise ValueError('Embedded NUL in encoded display')
        pos = len(output)
        next_offset = pos + 4 + len(raw) if index + 1 < len(segments) else continuation
        output.extend(b'\x09' + next_offset.to_bytes(2, 'little') + raw + b'\0')
        records.append(dict(offset=pos, next_offset=next_offset, raw_hex=raw.hex()))
    return start, records


def input_pair(name, alignment):
    japanese, korean = {}, {}
    for row in alignment['records']:
        if not row['active']:
            continue
        key = f"{row['original_start']:05X}={row['original_end_exclusive']-1:05X}"
        segments = [s['text'] for s in row['korean_segments']]
        value = segments[0] if len(segments) == 1 else segments
        if key in korean and korean[key] != value:
            raise ValueError('Conflicting editable text range ' + key)
        japanese[key], korean[key] = row['japanese'], value
    for suffix, generated in [('jpn', japanese), ('kor', korean)]:
        path = ROOT / 'script-pc98/YUWAKU' / (name + '_' + suffix + '.json')
        if not path.exists():
            save(path, generated)
        existing = json.loads(path.read_text(encoding='utf-8-sig'))
        if set(existing) - set(generated):
            raise ValueError('Editable JSON keys differ: ' + str(path))
        missing=set(generated)-set(existing)
        if missing:
            existing.update({key:generated[key] for key in generated if key in missing})
            save(path,existing)
        if suffix == 'jpn' and existing != generated:
            raise ValueError('Japanese reference differs: ' + str(path))
        if suffix == 'kor':
            korean = existing
    return korean


def build(name, inverse, alignment_path=None):
    source = (ROOT / 'jpn-pc98/YUWAKU' / name).read_bytes()
    special = {'N_START.BIN': 'startup_translation.json', 'N_LOAD_.BIN': 'load_translation.json'}
    if alignment_path is None:
        alignment_path = BASE / special[name] if name in special else BASE / 'opening_alignment' / (name + '.json')
    alignment = json.loads(alignment_path.read_text(encoding='utf-8'))
    assert digest(source) == alignment['source_hashes']['japanese']
    assert not alignment['conflicts']
    translations = input_pair(name, alignment)
    choices = {c['command_offset']: c for c in scan(ROOT / 'jpn-pc98/YUWAKU' / name)['candidates'] if c['opcode'] == 2}
    original_flow = analyze(source, choices)
    output, expected_prefix = bytearray(source), bytearray(source)
    writes, records, substitutions = [], [], []
    label_pointers = set()
    for row in alignment['records']:
        if not row['active']:
            continue
        key = f"{row['original_start']:05X}={row['original_end_exclusive']-1:05X}"
        text = translations[key]
        segments = [text] if isinstance(text, str) else text
        if not isinstance(segments, list) or not segments or not all(isinstance(s, str) for s in segments):
            raise ValueError('Expected string or nonempty string list at ' + key)
        for s in segments:
            for ch in ('\u3000', '\uFF36', '~'):
                if ch in s:
                    substitutions.append(dict(range=key, unicode=f'U+{ord(ch):04X}', count=s.count(ch),
                                              output={'\u3000':'8140','\uFF36':'56','~':inverse.get('~')}[ch]))
        encoded = [encode_text(s, inverse) for s in segments]
        pos = row['original_command']
        if row['kind'] == 'display':
            assert source[pos] == 9
            target, appended = append_displays(output, encoded, word(source, pos + 1))
            replacement = b'\x04' + target.to_bytes(2, 'little')
            field = pos
            records.extend(appended)
        else:
            if len(encoded) != 1:
                raise ValueError('Choice labels must be a single string')
            assert source[pos] == 2
            field = pos + 6 + 2 * (row['choice_index'] - 1)
            assert field not in label_pointers
            label_pointers.add(field)
            target = len(output)
            output.extend(encoded[0] + b'\0')
            replacement = target.to_bytes(2, 'little')
        if len(output) > LIMIT:
            raise ValueError(f'{name} exceeds the 32KB script area')
        output[field:field + len(replacement)] = replacement
        expected_prefix[field:field + len(replacement)] = replacement
        writes.append(dict(offset=field, original_hex=source[field:field+len(replacement)].hex(),
                           replacement_hex=replacement.hex(), range=key, kind=row['kind']))
    # Preserve the known N_LOAD out-of-file terminal edge as an EOF edge.
    # Otherwise its old EOF address would now enter the first appended text.
    eof_fields = [f['offset'] for n in original_flow['nodes'] for f in n['address_fields']
                  if f['value'] == len(source)]
    for field in eof_fields:
        assert name == 'N_LOAD_.BIN' and field == 0x437
        replacement = len(output).to_bytes(2, 'little')
        output[field:field+2] = replacement
        expected_prefix[field:field+2] = replacement
        writes.append(dict(offset=field, original_hex=source[field:field+2].hex(),
                           replacement_hex=replacement.hex(), range=None, kind='preserve EOF target'))
    assert output[:len(source)] == expected_prefix
    # The choice topology is unchanged; only the ten label-pointer fields move.
    for pos, choice in choices.items():
        for index, label in enumerate(choice['labels']):
            pointer = word(output, pos + 6 + 2 * index)
            zero = output.find(b'\0', pointer)
            assert zero >= pointer
            label.update(start=pointer, end_exclusive=zero, raw_hex=output[pointer:zero].hex())
    flow = analyze(bytes(output), choices)
    expected_stops = [dict(offset=len(output), reason='target outside file')] if eof_fields else []
    assert flow['stops'] == expected_stops and not flow['conflicts'], (flow['stops'], flow['conflicts'])
    display_nodes = {n['offset']: n for n in flow['nodes'] if 'text_start' in n}
    unchanged_displays = {n['offset'] for n in original_flow['nodes'] if 'text_start' in n}
    patched_positions = {w['offset'] for w in writes if w['kind']=='display'}
    assert set(display_nodes) == {r['offset'] for r in records} | (unchanged_displays - patched_positions)
    for record in records:
        pos = record['offset']
        assert word(output, pos+1) == record['next_offset']
        start, end = display_nodes[pos]['text_start'], display_nodes[pos]['text_end_exclusive']
        assert output[start:end] == bytes.fromhex(record['raw_hex'])
    manifest = dict(file=name, source_sha256=digest(source), output_sha256=digest(output),
                    original_size=len(source), output_size=len(output), maximum_size=LIMIT,
                    patched_displays=sum(w['kind']=='display' for w in writes),
                    appended_display_records=len(records), patched_choice_labels=len(label_pointers),
                    substitutions=substitutions, prefix_writes=writes,
                    structural_stops=flow['stops'], structural_overlaps=flow['conflicts'])
    return bytes(output), manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--deploy', action='store_true')
    args = parser.parse_args()
    table = json.loads(TABLE.read_text(encoding='utf-8-sig'))
    inverse = {v: k for k, v in table.items()}
    assert len(inverse) == len(table)
    previous_path = BASE / 'opening_patch_manifest.json'
    previous = json.loads(previous_path.read_text(encoding='utf-8')) if previous_path.exists() else None
    built = {name: build(name, inverse) for name in PATCH_NAMES}
    config = ROOT / 'yuwaku-pc98.conf'
    old_config = config.read_bytes()
    if args.deploy:
        assert FONT.is_file()
        for engine in ('CINEMA.BIN', 'MB3N.BIN'):
            assert (ROOT/'kor-pc98-dosbox-x/YUWAKU'/engine).read_bytes() == (ROOT/'jpn-pc98/YUWAKU'/engine).read_bytes()
        for name, (data, manifest) in built.items():
            runtime = (ROOT / 'kor-pc98-dosbox-x/YUWAKU' / name).read_bytes()
            allowed = {manifest['source_sha256'], manifest['output_sha256']}
            if previous:
                allowed.update(r['output_sha256'] for r in previous['files'] if r['file'] == name)
            if digest(runtime) not in allowed:
                raise ValueError('Runtime has unrecognized changes: ' + name)
        new_config, count = re.subn(r'(?m)^(pc-98 anex86 font\s*=\s*)[^\r\n]*',
                                    lambda m: m.group(1) + FONT.name,
                                    old_config.decode('utf-8-sig'))
        assert count == 1
        BACKUP.mkdir(parents=True, exist_ok=True)
        for name in (*PATCH_NAMES, 'yuwaku-pc98.conf'):
            src = config if name == 'yuwaku-pc98.conf' else ROOT / 'kor-pc98-dosbox-x/YUWAKU' / name
            if not (BACKUP / name).exists():
                shutil.copy2(src, BACKUP / name)
    for name, (data, manifest) in built.items():
        assert data != (ROOT / 'jpn-pc98/YUWAKU' / name).read_bytes()
        (ROOT / 'kor-pc98/YUWAKU').mkdir(exist_ok=True)
        (ROOT / 'kor-pc98/YUWAKU' / name).write_bytes(data)
        if args.deploy:
            shutil.copy2(ROOT / 'kor-pc98/YUWAKU' / name, ROOT / 'kor-pc98-dosbox-x/YUWAKU' / name)
            assert (ROOT/'kor-pc98-dosbox-x/YUWAKU'/name).read_bytes() == data
    if args.deploy:
        config.write_bytes(new_config.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))
    save(previous_path, dict(method='PC-98 opening test; append opcode09 records and choice strings; original code addresses preserved',
                             deployed=args.deploy, font=str(FONT), font_sha256=digest(FONT.read_bytes()),
                             font_table=str(TABLE), font_table_sha256=digest(TABLE.read_bytes()),
                             backup=str(BACKUP), runtime_verified=False,
                             files=[m for _, m in built.values()]))
    for _, m in built.values():
        print(m['file'], m['original_size'], '->', m['output_size'], 'bytes;',
              m['patched_displays'], 'displays;', m['patched_choice_labels'], 'choice labels')
    print('Deployed:', args.deploy)


if __name__ == '__main__':
    main()
