"""Find structurally validated choice candidates; does not prove reachability."""
import json
from pathlib import Path

from .paths import ROOT


def word(data, pos):
    return int.from_bytes(data[pos:pos + 2], 'little')


def scan(path, decode_text=None, allow_external_labels=False):
    data = path.read_bytes()
    rows = []
    for pos, opcode in enumerate(data):
        if opcode not in (2, 0x48) or pos + 26 > len(data):
            continue
        count = data[pos + 3]
        end = word(data, pos + 1)
        table = pos + (6 if opcode == 2 else 8)
        slots = 10 if opcode == 2 else count
        if not 1 <= count <= 10 or not table + 2 * slots <= end < len(data):
            continue
        labels = []
        for index in range(slots):
            field = table + 2 * index
            pointer = word(data, field)
            limit = len(data) if allow_external_labels else end
            lower = 0 if allow_external_labels else table + 2 * slots
            zero = data.find(b'\0', pointer, limit)
            if not lower <= pointer <= zero < limit:
                break
            raw = data[pointer:zero]
            try:
                text = decode_text(raw) if decode_text else raw.decode('cp932')
            except (UnicodeError, ValueError):
                break
            labels.append(dict(pointer_field=field, start=pointer,
                               end_exclusive=zero, raw_hex=raw.hex(), text=text))
        if len(labels) != slots:
            continue
        variable = word(data, pos + 4)
        branch = None
        # Local producer/consumer evidence only: no intervening instruction.
        if opcode == 2 and data[end:end + 3] == bytes((5, variable & 255, variable >> 8)):
            table_end = end + 3 + 2 * (count + 1)
            if table_end <= len(data):
                targets = [word(data, end + 3 + 2 * i) for i in range(count + 1)]
                if all(target < len(data) for target in targets):
                    branch = dict(command_offset=end, index_range=[0, count],
                                  table_end_exclusive=table_end, targets=targets,
                                  condition='ordinary opcode02 input yields cancel=0 or choice=1..count; external INT/call behavior not runtime verified')
        rows.append(dict(command_offset=pos, opcode=opcode, next_offset=end,
                         count=count, variable_address=variable,
                         mask_address=word(data, pos + 6) if opcode == 0x48 else None,
                         labels=labels, immediate_branch=branch))
    return dict(source=str(path.relative_to(ROOT)), candidates=rows)


def main():
    report = dict(method='structural choice scan; NOT proven command boundaries or reachability',
                  files=[scan(p) for p in sorted((ROOT / 'jpn-pc98/YUWAKU').glob('N_*.BIN'))])
    out = (ROOT/'reverse/yuuwaku/choice_candidates.json')
    with out.open('w', encoding='utf-8', newline='\r\n') as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    rows = [r for f in report['files'] for r in f['candidates']]
    print('choice candidates:', len(rows))
    print('opcode02:', sum(r['opcode'] == 2 for r in rows))
    print('opcode48:', sum(r['opcode'] == 0x48 for r in rows))
    print('immediate bounded branch candidates:', sum(r['immediate_branch'] is not None for r in rows))
    # Verify every saved label against its exact source slice.
    for file in report['files']:
        data = (ROOT / file['source']).read_bytes()
        for row in file['candidates']:
            for label in row['labels']:
                assert bytes.fromhex(label['raw_hex']) == data[label['start']:label['end_exclusive']]
                assert data[label['end_exclusive']] == 0
    print('all candidate label source slices verified')


if __name__ == '__main__':
    main()
