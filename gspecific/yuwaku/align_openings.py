"""Link three identical Japanese opening bases to executed Korean text records."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import capstone
from .parse_control_flow import ROOT, analyze, save, word
from .probe_choices import scan

from .paths import BASE
NAMES = ('N_OPEN_.BIN', 'N_OPEN_1.BIN', 'N_OPEN_2.BIN')
from .paths import TABLE
CONTROLS = re.compile(r'\\[A-Za-z][0-9]*')
tables = json.loads((ROOT / 'fmtown-extracted/korean-code/tables.json').read_text(encoding='utf-8'))
first, second = (bytes.fromhex(tables[k]) for k in ('first_byte_table', 'second_byte_table'))
HANGUL = {bytes((first[i // 189], second[i % 189])): chr(0xAC00 + i) for i in range(11172)}


def decode_korean(raw):
    out = []
    pos = 0
    while pos < len(raw):
        pair = raw[pos:pos + 2]
        lead = raw[pos]
        if pair in HANGUL:
            out.append(HANGUL[pair])
            pos += 2
        elif 0x81 <= lead <= 0x9F or 0xE0 <= lead <= 0xFC:
            if len(pair) != 2:
                raise ValueError('truncated Japanese pair')
            out.append(pair.decode('cp932'))
            pos += 2
        else:
            out.append(raw[pos:pos + 1].decode('cp932'))
            pos += 1
    return ''.join(out)


def resolve(data, nodes, start, opcode):
    pos, path = start, []
    while pos not in path:
        path.append(pos)
        node = nodes.get(pos)
        if node is None or not node['size']:
            return None, path, 'target not on analyzed instruction path'
        if data[pos] == opcode:
            return pos, path, None
        if data[pos] != 4:
            return None, path, 'unexpected opcode'
        pos = word(data, pos + 1)
    return None, path, 'jump cycle'


def display_chain(data, nodes, start, expected_next, original_heads):
    segments, visited = [], set()
    pos = start
    while pos not in visited:
        visited.add(pos)
        node = nodes.get(pos)
        if node is None or not node['size']:
            return segments, 'continuation not on analyzed path'
        if data[pos] == 9:
            if pos != start and pos in original_heads:
                return segments, 'continuation enters another original display'
            segments.append(dict(command=pos, start=node['text_start'],
                                 end_exclusive=node['text_end_exclusive'],
                                 next_offset=word(data, pos + 1)))
        elif data[pos] != 4:
            return segments, 'non-display instruction before original continuation'
        pos = word(data, pos + 1)
        if pos == expected_next:
            return segments, None
    return segments, 'continuation cycle'


def compatibility():
    pc = json.loads((BASE / 'ida_handlers.json').read_text(encoding='utf-8'))
    fm = json.loads((BASE / 'ida_fmtown_handlers.json').read_text(encoding='utf-8'))
    source = (ROOT / 'fmtown-extracted/jpn/CINEMA.BIN').read_bytes()
    assert source == (ROOT / 'fmtown-extracted/kor/CINEMA.BIN').read_bytes()
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_16)
    count = 0
    for h in fm['handlers']:
        for ins in h['instructions']:
            raw = bytes.fromhex(ins['bytes'])
            assert raw == source[ins['address']:ins['address'] + ins['size']]
            independent = list(decoder.disasm(raw, ins['address']))
            assert len(independent) == 1 and independent[0].size == ins['size']
            assert not ins['disassembly'].startswith('db ')
            count += 1
    assert {h['opcode'] for h in pc['handlers']} == {h['opcode'] for h in fm['handlers']}
    return dict(fmtown_interpreter_sha256=hashlib.sha256(source).hexdigest(),
                japanese_korean_interpreters_identical=True,
                handlers=len(fm['handlers']), verified_instruction_occurrences=count,
                scope='opening opcodes reviewed for operand positions and continuation behavior; external platform helpers differ')


def main():
    evidence = compatibility()
    available = set(json.loads(TABLE.read_text(encoding='utf-8-sig')).values())
    missing = Counter()
    missing_records = Counter()
    summaries = []
    for name in NAMES:
        jp_path = ROOT / 'fmtown-extracted/jpn' / name
        ko_path = ROOT / 'fmtown-extracted/kor' / name
        jp, ko = jp_path.read_bytes(), ko_path.read_bytes()
        assert jp == (ROOT / 'jpn-pc98/YUWAKU' / name).read_bytes()
        jchoices = {c['command_offset']: c for c in scan(jp_path)['candidates'] if c['opcode'] == 2}
        kchoices = {c['command_offset']: c for c in scan(ko_path, decode_korean, True)['candidates'] if c['opcode'] == 2}
        jflow, kflow = analyze(jp, jchoices), analyze(ko, kchoices)
        knodes = {n['offset']: n for n in kflow['nodes']}
        original_heads = {resolve(ko, knodes, n['offset'], 9)[0]
                          for n in jflow['nodes'] if n['opcode'] == 9 and n['size']}
        rows, conflicts = [], []

        def add_row(kind, origin, target, start, end, kstart, kend, path, active=True, segments=None):
            original_raw, translated_raw = jp[start:end], ko[kstart:kend]
            japanese = original_raw.decode('cp932')
            if segments is None:
                segments = [dict(command=target, start=kstart, end_exclusive=kend)]
            korean = ''.join(decode_korean(ko[s['start']:s['end_exclusive']]) for s in segments)
            unsupported = Counter(ch for ch in CONTROLS.sub('', korean)
                                  if ch not in available and not 0x20 <= ord(ch) <= 0x7E)
            if active:
                missing.update(unsupported)
                missing_records.update(unsupported.keys())
            rows.append(dict(kind=kind, original_command=origin, korean_command=target,
                             jump_path=path, active=active, original_start=start,
                             original_end_exclusive=end, korean_start=kstart,
                             korean_end_exclusive=kend, japanese=japanese, korean=korean,
                             japanese_raw_hex=original_raw.hex(), korean_raw_hex=translated_raw.hex(),
                             korean_segments=[dict(**s, raw_hex=ko[s['start']:s['end_exclusive']].hex(),
                                                   text=decode_korean(ko[s['start']:s['end_exclusive']]))
                                              for s in segments],
                             raw_unchanged=original_raw == translated_raw,
                             controls_match=CONTROLS.findall(japanese) == CONTROLS.findall(korean),
                             unsupported_characters=[dict(character=ch, unicode=f'U+{ord(ch):04X}', count=n)
                                                     for ch, n in sorted(unsupported.items())]))

        for node in jflow['nodes']:
            pos, op = node['offset'], node['opcode']
            if op not in (2, 9) or not node['size']:
                continue
            target, path, error = resolve(ko, knodes, pos, op)
            if error:
                conflicts.append(dict(original_command=pos, kind='resolution', path=path, reason=error))
                continue
            if op == 2 and word(jp, pos + 1) != word(ko, target + 1):
                conflicts.append(dict(original_command=pos, korean_command=target, kind='continuation mismatch',
                                      japanese_next=word(jp, pos+1), korean_next=word(ko, target+1)))
            if op == 9:
                knode = knodes[target]
                segments, chain_error = display_chain(ko, knodes, target, word(jp, pos + 1), original_heads)
                if chain_error:
                    conflicts.append(dict(original_command=pos, korean_command=target,
                                          kind='display continuation', reason=chain_error))
                add_row('display', pos, target, node['text_start'], node['text_end_exclusive'],
                        knode['text_start'], knode['text_end_exclusive'], path, segments=segments)
            else:
                jchoice, kchoice = jchoices[pos], kchoices[target]
                if (jchoice['count'], jchoice['variable_address']) != (kchoice['count'], kchoice['variable_address']):
                    conflicts.append(dict(original_command=pos, kind='choice structure mismatch'))
                for index, (jl, kl) in enumerate(zip(jchoice['labels'], kchoice['labels'])):
                    add_row('choice_label', pos, target, jl['start'], jl['end_exclusive'],
                            kl['start'], kl['end_exclusive'], path, index < jchoice['count'])
                    rows[-1]['choice_index'] = index + 1
        mapped = {s['command'] for r in rows if r['kind'] == 'display' for s in r['korean_segments']}
        extra = [n['offset'] for n in kflow['nodes'] if 'text_start' in n and n['offset'] not in mapped]
        summary = dict(file=name, display_pairs=sum(r['kind']=='display' for r in rows),
                       choice_sites=sum(n['opcode']==2 for n in jflow['nodes']),
                       choice_label_pairs=sum(r['kind']=='choice_label' for r in rows),
                       active_choice_labels=sum(r['kind']=='choice_label' and r['active'] for r in rows),
                       relocated_displays=sum(r['kind']=='display' and len(r['jump_path'])>1 for r in rows),
                       split_displays=sum(r['kind']=='display' and len(r['korean_segments'])>1 for r in rows),
                       conflicts=len(conflicts), extra_korean_display_commands=extra,
                       controls_changed=sum(not r['controls_match'] for r in rows),
                       korean_flow_stops=kflow['stops'], korean_flow_overlaps=kflow['conflicts'])
        summaries.append(summary)
        save(BASE / 'opening_alignment' / (name + '.json'),
             dict(method='identical Japanese bases; original instruction locations followed through Korean opcode04 chains; static paths only',
                  source_hashes=dict(japanese=hashlib.sha256(jp).hexdigest(), korean=hashlib.sha256(ko).hexdigest()),
                  summary=summary, records=rows, conflicts=conflicts))
        save(BASE / 'fmtown_opening_flow/jpn' / (name + '.json'), jflow)
        save(BASE / 'fmtown_opening_flow/kor' / (name + '.json'), kflow)
    save(BASE / 'opening_alignment/summary.json', dict(compatibility=evidence, files=summaries,
         output_table=str(TABLE), table_sha256=hashlib.sha256(TABLE.read_bytes()).hexdigest(),
         policy='ASCII passes separately; no Unicode normalization or silent substitutions; U+3000 layout spaces reported separately',
         unsupported=[dict(character=ch, unicode=f'U+{ord(ch):04X}', occurrences=n,
                           records=missing_records[ch], category='layout space' if ch=='\u3000' else
                           'Hangul' if 0xAC00<=ord(ch)<=0xD7A3 else 'other') for ch,n in sorted(missing.items())]))
    for summary in summaries:
        print(json.dumps(summary, ensure_ascii=True))
    print('unsupported distinct',len(missing),'Hangul',sum(0xAC00<=ord(ch)<=0xD7A3 for ch in missing))


if __name__ == '__main__':
    main()
