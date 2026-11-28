"""Conservative PC-98 Yuuwaku control-flow analysis, not a translation writer."""
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
from .probe_choices import scan

from .paths import ROOT
# Locally observed continuation widths, assuming external helpers return normally.
WIDTHS = {}
for width, ops in {
    1: '06 0C 0D 0E 0F 10 11 18 19 1A 1D 1F 20 2B 31 37 38 3F 41 44 45 47 4A 4B 4C 4D 4E 4F 50 51',
    2: '12 25 28 2D 2E 30 36 39 3B 3D 43',
    3: '0B 13 15 1B 1C 1E 27 29 2A 2C 34 40 49 52',
    4: '07 21 22',
    5: '26',
    7: '23 24',
}.items():
    WIDTHS.update({int(op, 16): width for op in ops.split()})
# Embedded payloads have explicit next offsets; only the three-byte header is code.
STORED_NEXT = {3, 4, 9, 0x0A, 0x17, 0x2F, 0x35, 0x3A, 0x3C, 0x3E, 0x42}
STOP = {0: 'native script code call', 0x14: 'anomalous SI/DS restoration',
        0x48: 'filtered choice not yet integrated', 0xFF: 'debug interrupt'}


def word(data, pos):
    if pos + 2 > len(data):
        raise ValueError('truncated WORD')
    return int.from_bytes(data[pos:pos + 2], 'little')


def reviewed_native(data, pos):
    target = word(data, pos + 1)
    raw = data[target:target + 6]
    # MB3N INT40/AH=1E changes palette output, restores SI/DS and IRETs.
    # The engine's opcode00 wrapper restores registers/flags after RETF.
    if raw not in (bytes.fromhex('b8001ecd40cb'), bytes.fromhex('b8011ecd40cb')):
        return None
    return dict(target=target, end_exclusive=target + 6, raw_hex=raw.hex(),
                palette_mode=raw[1], assumption='PC-98 MB3N interrupt40 implementation; normal return')


def analyze(data, choices):
    nodes = {}
    stops = set()
    data_spans = set()
    # state: script offset, return stack, immediate known (variable, max index)
    pending = deque([(0, (), None)])
    seen = set()
    while pending:
        pos, stack, bound = pending.popleft()
        state = (pos, stack, bound)
        if state in seen:
            continue
        seen.add(state)
        if len(seen) > 100000:
            stops.add((pos, 'state limit reached'))
            break
        if not 0 <= pos < len(data):
            stops.add((pos, 'target outside file'))
            continue
        op = data[pos]
        node = nodes.setdefault(pos, dict(offset=pos, opcode=op, size=0,
                                         successors=set(), address_fields=set()))
        successors = []
        fields = []
        width = WIDTHS.get(op)
        try:
            if op == 0:
                native = reviewed_native(data, pos)
                if native is None:
                    stops.add((pos, STOP[op]))
                    continue
                width = 3
                fields = [pos + 1]
                node['native'] = native
                data_spans.add((native['target'], native['end_exclusive'], 'native code'))
                successors = [(pos + 3, stack, None)]
            elif op == 0x16:
                zero = data.find(b'\0', pos + 1)
                if zero < 0:
                    raise ValueError('unterminated script filename')
                filename = data[pos + 1:zero].decode('cp932')
                width = 1
                node['script_transfer'] = dict(filename=filename, entry_offset=0,
                                               resets_return_stack=True,
                                               filename_start=pos + 1,
                                               filename_end_exclusive=zero,
                                               raw_hex=data[pos + 1:zero].hex())
                data_spans.add((pos + 1, zero + 1, 'script filename'))
                # No same-file successor: the script buffer is replaced.
            elif op in STOP:
                stops.add((pos, STOP[op]))
                continue
            elif op == 1:
                width = 1  # engine exit, no successor
            elif op == 2:
                choice = choices.get(pos)
                if choice is None:
                    stops.add((pos, 'choice layout did not pass structural checks'))
                    continue
                width = 26
                fields = [pos + 1] + [label['pointer_field'] for label in choice['labels']]
                for label in choice['labels']:
                    data_spans.add((label['start'], label['end_exclusive'] + 1, 'choice label'))
                successors = [(choice['next_offset'], stack,
                               (choice['variable_address'], choice['count']))]
            elif op == 5:
                if bound is None or word(data, pos + 1) != bound[0]:
                    stops.add((pos, 'indexed branch without proven immediate producer'))
                    continue
                width = 3 + 2 * (bound[1] + 1)
                fields = list(range(pos + 3, pos + width, 2))
                successors = [(word(data, field), stack, None) for field in fields]
            elif op == 8:
                width = 7
                fields = [pos + 5]
                successors = [(pos + 7, stack, None), (word(data, pos + 5), stack, None)]
            elif op == 0x32:
                width = 3
                fields = [pos + 1]
                if len(stack) >= 16:
                    stops.add((pos, 'script call depth limit'))
                else:
                    successors = [(word(data, pos + 1), stack + (pos + 3,), None)]
            elif op == 0x33:
                width = 1
                if not stack:
                    stops.add((pos, 'script return with unknown caller'))
                else:
                    successors = [(stack[-1], stack[:-1], None)]
            elif op in STORED_NEXT:
                width = 3
                fields = [pos + 1]
                successors = [(word(data, pos + 1), stack, None)]
                if op == 9:
                    zero = data.find(b'\0', pos + 3)
                    if zero < 0:
                        raise ValueError('unterminated display text')
                    data_spans.add((pos + 3, zero + 1, 'display text'))
                    node['text_start'] = pos + 3
                    node['text_end_exclusive'] = zero
            elif width is not None:
                if op == 0x29:
                    fields = [pos + 1]  # pointer to palette data
                successors = [(pos + width, stack, None)]
            else:
                stops.add((pos, 'unsupported opcode'))
                continue
            if pos + width > len(data):
                raise ValueError('truncated command')
            node['size'] = width
            node['address_fields'].update(fields)
            for successor in successors:
                node['successors'].add(successor[0])
                pending.append(successor)
        except (ValueError, UnicodeDecodeError) as error:
            stops.add((pos, str(error)))
    # Keep all bytes, including unresolved areas, in a non-overlapping partition.
    # This tests lossless storage only, NOT relocation or complete semantic encoding.
    boundaries = {0, len(data)}
    for node in nodes.values():
        boundaries.add(node['offset'])
        boundaries.add(node['offset'] + node['size'])
    for start, end, _ in data_spans:
        boundaries.update((start, end))
    boundaries = sorted(boundaries)
    chunks = [dict(start=start, raw_hex=data[start:end].hex())
              for start, end in zip(boundaries, boundaries[1:])]
    assert b''.join(bytes.fromhex(chunk['raw_hex']) for chunk in chunks) == data
    # Reconstruct address-bearing command bytes from typed WORD fields.
    for node in nodes.values():
        pos, size = node['offset'], node['size']
        raw = bytearray(data[pos:pos + size])
        addresses = []
        for field in sorted(node['address_fields']):
            value = word(data, field)
            raw[field - pos:field - pos + 2] = value.to_bytes(2, 'little')
            addresses.append(dict(offset=field, value=value))
        assert bytes(raw) == data[pos:pos + size]
        node['address_fields'] = addresses
        node['successors'] = sorted(node['successors'])
        node['raw_hex'] = bytes(raw).hex()
    conflicts = []
    spans = sorted((n['offset'], n['offset'] + n['size']) for n in nodes.values() if n['size'])
    for a, b in zip(spans, spans[1:]):
        if a[1] > b[0]:
            conflicts.append(dict(kind='command overlap', first=a, second=b))
    for start, end, kind in sorted(data_spans):
        for a, b in spans:
            if a >= end:
                break
            if b > start:
                conflicts.append(dict(kind='code overlaps ' + kind, code=[a, b], data=[start, end]))
    return dict(sha256=hashlib.sha256(data).hexdigest(), size=len(data),
                states=len(seen), nodes=sorted(nodes.values(), key=lambda n: n['offset']),
                stops=[dict(offset=p, reason=r) for p, r in sorted(stops)],
                data_spans=[dict(start=s, end_exclusive=e, kind=k) for s, e, k in sorted(data_spans)],
                conflicts=conflicts, chunks=chunks, lossless_storage_verified=True)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main():
    summary = []
    for path in sorted((ROOT / 'jpn-pc98/YUWAKU').glob('N_*.BIN')):
        choices = {r['command_offset']: r for r in scan(path)['candidates'] if r['opcode'] == 2}
        report = analyze(path.read_bytes(), choices)
        report['source'] = str(path.relative_to(ROOT))
        report['method'] = 'static possible paths from offset 0; assumes external helpers return and do not alter script flow; NOT runtime reachability'
        save((ROOT/'reverse/yuuwaku/flow') / (path.name + '.json'), report)
        summary.append(dict(file=path.name, nodes=len(report['nodes']),
                            choices=sum(n['opcode'] == 2 and n['size'] > 0 for n in report['nodes']),
                            texts=sum('text_start' in n for n in report['nodes']),
                            conflicts=len(report['conflicts']), stops=report['stops']))
    save((ROOT/'reverse/yuuwaku/flow_summary.json'), summary)
    print('files', len(summary), 'nodes', sum(r['nodes'] for r in summary),
          'choices', sum(r['choices'] for r in summary), 'texts', sum(r['texts'] for r in summary),
          'conflicts', sum(r['conflicts'] for r in summary))
    print('stop reasons', dict(Counter(s['reason'] for r in summary for s in r['stops'])))


if __name__ == '__main__':
    main()
