"""Reuse FM Korean load-menu text using explicit PC/FM UI correspondences."""
import hashlib
import json

from .align_openings import BASE, ROOT, NAMES, decode_korean, resolve
from .parse_control_flow import analyze, save, word
from .probe_choices import scan


def main():
    name = 'N_LOAD_.BIN'
    pc = (ROOT/'jpn-pc98/YUWAKU'/name).read_bytes()
    jp = (ROOT/'fmtown-extracted/jpn'/name).read_bytes()
    ko = (ROOT/'fmtown-extracted/kor'/name).read_bytes()
    choices = {}
    flows = {}
    for language in ('jpn', 'kor'):
        path = ROOT/'fmtown-extracted'/language/name
        choices[language] = {c['command_offset']: c for c in scan(
            path, decode_korean if language=='kor' else None, True)['candidates'] if c['opcode']==2}
        flows[language] = analyze(path.read_bytes(), choices[language])
    knodes = {n['offset']: n for n in flows['kor']['nodes']}
    pc_choices = {c['command_offset']: c for c in scan(ROOT/'jpn-pc98/YUWAKU'/name)['candidates'] if c['opcode']==2}
    pcnodes = {n['offset']: n for n in analyze(pc, pc_choices)['nodes']}
    rows = []
    for pcpos, fmpos in [(0xE4,0x6A),(0x199,0x105),(0x250,0x1B6),(0x2DC,0x236)]:
        target, path, error = resolve(ko, knodes, fmpos, 9)
        assert error is None
        assert word(ko,target+1) == word(jp,fmpos+1)
        node, knode = pcnodes[pcpos], knodes[target]
        raw = ko[knode['text_start']:knode['text_end_exclusive']]
        rows.append(dict(kind='display', active=True, original_command=pcpos,
                         original_start=node['text_start'], original_end_exclusive=node['text_end_exclusive'],
                         japanese=pc[node['text_start']:node['text_end_exclusive']].decode('cp932'),
                         korean_segments=[dict(text=decode_korean(raw), raw_hex=raw.hex(),
                                               reference='fmtown-extracted/kor/'+name, command=target)],
                         correspondence=dict(fmtown_japanese_command=fmpos, korean_jump_path=path,
                                             basis='same load UI function, menu order and continuation structure')))
    # PC shows a speaker label where FM displays an empty indentation/newline.
    # Reuse the exact same Japanese name from the already verified opening.
    for pcpos in (0xD6,0x18B,0x242,0x2CB):
        node=pcnodes[pcpos]
        japanese=pc[node['text_start']:node['text_end_exclusive']].decode('cp932')
        candidates=[]
        for opening in NAMES:
            report=json.loads((BASE/'opening_alignment'/(opening+'.json')).read_text(encoding='utf-8'))
            candidates.extend((opening,r) for r in report['records'] if r['kind']=='display' and r['japanese']==japanese)
        assert candidates
        assert len({r['korean'] for _,r in candidates})==1
        opening, reference=candidates[0]
        rows.append(dict(kind='display',active=True,original_command=pcpos,
                         original_start=node['text_start'],original_end_exclusive=node['text_end_exclusive'],
                         japanese=japanese,korean_segments=[dict(text=reference['korean'],
                         reference='opening_alignment/'+opening+'.json', command=reference['original_command'])],
                         correspondence=dict(basis='identical Japanese speaker label in verified FM opening')))
    for pcpos,fmpos in [(0x10C,0x92),(0x1C3,0x12F),(0x274,0x1D4)]:
        original, translated = pc_choices[pcpos], choices['kor'][fmpos]
        assert original['count']==translated['count']
        assert original['variable_address']==translated['variable_address']
        for index,(left,right) in enumerate(zip(original['labels'][:original['count']],translated['labels'])):
            rows.append(dict(kind='choice_label',active=True,original_command=pcpos,choice_index=index+1,
                             original_start=left['start'],original_end_exclusive=left['end_exclusive'],
                             japanese=left['text'],korean_segments=[dict(text=right['text'],raw_hex=right['raw_hex'],
                             reference='fmtown-extracted/kor/'+name,command=fmpos,choice_index=index+1)]))
    for pos,text in [(0x7F,'플로피디스크 드라이브에 B 디스크를 넣고\\n'),
                     (0xB9,'키를 눌러 주세요\\f')]:
        node=pcnodes[pos]
        rows.append(dict(kind='display',active=True,original_command=pos,
            original_start=node['text_start'],original_end_exclusive=node['text_end_exclusive'],
            japanese=pc[node['text_start']:node['text_end_exclusive']].decode('cp932'),
            korean_segments=[dict(text=text,reference='PC-only floppy instructions; no FM equivalent')]))
    save(BASE/'load_translation.json',dict(origin='FM Korean load UI; PC-specific speaker labels reuse verified FM opening name',
         source_hashes=dict(japanese=hashlib.sha256(pc).hexdigest(),fmtown_japanese=hashlib.sha256(jp).hexdigest(),
                            fmtown_korean=hashlib.sha256(ko).hexdigest()),
         conflicts=[],records=rows,untranslated_pc_only_commands=[]))
    print('Load translations:',len(rows),'records; includes two PC-only floppy instruction translations')


if __name__=='__main__':
    main()
