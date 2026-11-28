from pathlib import Path
"""Reuse FM Korean translations on the PC-98 scenario's own command graph."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import hashlib
import json
import unicodedata
import re

from .align_openings import BASE, ROOT, decode_korean, resolve, display_chain
from .parse_control_flow import analyze, save, word
from .probe_choices import scan

EXISTING = {'N_START.BIN','N_LOAD_.BIN','N_OPEN_.BIN','N_OPEN_1.BIN','N_OPEN_2.BIN'}


def norm(text):
    return unicodedata.normalize('NFKC', text).strip(' \u3000')


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def parse(path, korean=False):
    choices={c['command_offset']:c for c in scan(path,decode_korean if korean else None,True)['candidates'] if c['opcode']==2}
    return analyze(path.read_bytes(),choices),choices


def fm_records(name):
    jp_path=ROOT/'fmtown-extracted/jpn'/name;ko_path=ROOT/'fmtown-extracted/kor'/name
    jp,ko=jp_path.read_bytes(),ko_path.read_bytes()
    jf,jc=parse(jp_path);kf,kc=parse(ko_path,True)
    assert not jf['conflicts'] and not kf['conflicts'],name
    knodes={n['offset']:n for n in kf['nodes']}
    heads={resolve(ko,knodes,n['offset'],9)[0] for n in jf['nodes'] if 'text_start' in n}
    rows=[];conflicts=[]
    for node in jf['nodes']:
        pos,op=node['offset'],node['opcode']
        if op not in (2,9) or not node['size']:continue
        target,path,error=resolve(ko,knodes,pos,op)
        if error:
            conflicts.append(dict(command=pos,error=error));continue
        if op==9:
            segments,error=display_chain(ko,knodes,target,word(jp,pos+1),heads)
            if error:
                conflicts.append(dict(command=pos,error=error));continue
            rows.append(dict(kind='display',japanese=jp[node['text_start']:node['text_end_exclusive']].decode('cp932'),
                original_command=pos,korean_segments=[dict(**s,text=decode_korean(ko[s['start']:s['end_exclusive']]),
                raw_hex=ko[s['start']:s['end_exclusive']].hex(),reference='fmtown-extracted/kor/'+name) for s in segments]))
        else:
            left,right=jc[pos],kc[target]
            assert (left['count'],left['variable_address'])==(right['count'],right['variable_address'])
            rows.append(dict(kind='choice',original_command=pos,count=left['count'],variable_address=left['variable_address'],
                japanese_labels=[x['text'] for x in left['labels'][:left['count']]],
                korean_labels=[dict(text=x['text'],raw_hex=x['raw_hex'],reference='fmtown-extracted/kor/'+name,
                                    command=target,choice_index=i+1) for i,x in enumerate(right['labels'][:right['count']])]))
    save(BASE/'fm_dialogue_alignment'/(name+'.json'),dict(records=rows,conflicts=conflicts,
         japanese_sha256=hash_bytes(jp),korean_sha256=hash_bytes(ko),japanese_stops=jf['stops'],korean_stops=kf['stops']))
    return rows,conflicts


def main():
    overrides=json.loads((Path(__file__).parent/'data/scenario_overrides.json').read_text(encoding='utf-8'))
    references={};global_text=defaultdict(list);global_label=defaultdict(list);fm_conflicts=[]
    for path in sorted((ROOT/'fmtown-extracted/jpn').glob('N_*.BIN')):
        if path.name=='N_START.BIN':continue
        rows,conflicts=fm_records(path.name);references[path.name]=rows
        fm_conflicts.extend(dict(file=path.name,**c) for c in conflicts)
        for row in rows:
            if row['kind']=='display':global_text[norm(row['japanese'])].append(row)
            else:
                for jp,ko in zip(row['japanese_labels'],row['korean_labels']):global_label[norm(jp)].append(ko)
    summaries=[];unmatched=[]
    for path in sorted((ROOT/'jpn-pc98/YUWAKU').glob('N_*.BIN')):
        if path.name in EXISTING:continue
        raw=path.read_bytes();flow,choices=parse(path)
        source=[n for n in flow['nodes'] if 'text_start' in n]
        source_text=[raw[n['text_start']:n['text_end_exclusive']].decode('cp932') for n in source]
        target=[r for r in references[path.name] if r['kind']=='display']
        matching={}
        matcher=SequenceMatcher(None,[norm(t) for t in source_text],[norm(r['japanese']) for r in target],autojunk=False)
        for block in matcher.get_matching_blocks():
            for i in range(block.size):matching[block.a+i]=(target[block.b+i],'ordered exact Japanese text')
        for i,text in enumerate(source_text):
            if i in matching:continue
            candidates=global_text[norm(text)]
            translations={tuple(s['text'] for s in r['korean_segments']) for r in candidates}
            if len(translations)==1:matching[i]=(candidates[0],'unique translation of exact Japanese text')
        for i,(node,text) in enumerate(zip(source,source_text)):
            if i in matching:continue
            key=f"{node['offset']:04X}"
            reviewed=overrides['reviewed_fm'].get(path.name,{}).get(key)
            specific=overrides['pc_specific'].get(path.name,{}).get(key)
            disk=re.fullmatch(r'ディスク([B-E])を入れてキーを押して下さい\\f',norm(text))
            if reviewed:
                reference=next(r for r in target if r['original_command']==int(reviewed,16))
                segments=[dict(s) for s in reference['korean_segments']]
                ending=re.search(r'\\[nf]$',text)
                if ending:segments[-1]['text']=re.sub(r'\\[nf]$',lambda m:ending.group(),segments[-1]['text'])
                matching[i]=(dict(reference,korean_segments=segments),'reviewed FM correspondence; PC final control retained')
            elif specific is not None or disk:
                translated=specific if specific is not None else '디스크 '+disk.group(1)+'를 넣고 키를 눌러 주세요\\f'
                # JSON backslashes are literal in this engine's display language.
                translated=translated.replace('\\\\','\\')
                matching[i]=(dict(original_command=None,korean_segments=[dict(text=translated,
                    reference='scenario_overrides.json' if specific else 'PC-only disk prompt')]),
                    'PC-specific translation/resegmentation')
        rows=[];missing=[]
        for i,(node,japanese) in enumerate(zip(source,source_text)):
            if i not in matching:
                missing.append(dict(kind='display',command=node['offset'],japanese=japanese,
                                    before=source_text[max(0,i-1)],after=source_text[min(len(source_text)-1,i+1)]));continue
            reference,basis=matching[i]
            rows.append(dict(kind='display',active=True,original_command=node['offset'],original_start=node['text_start'],
                original_end_exclusive=node['text_end_exclusive'],japanese=japanese,korean_segments=reference['korean_segments'],
                correspondence=dict(basis=basis,fmtown_japanese_command=reference['original_command'])))
        pc_choices=[choices[n['offset']] for n in flow['nodes'] if n['opcode']==2 and n['size']]
        fm_choices=[r for r in references[path.name] if r['kind']=='choice']
        signature=lambda r:tuple(norm(x) for x in (r['japanese_labels'] if 'japanese_labels' in r else [x['text'] for x in r['labels'][:r['count']]]))
        matched_choices={}
        cm=SequenceMatcher(None,[signature(c) for c in pc_choices],[signature(c) for c in fm_choices],autojunk=False)
        for block in cm.get_matching_blocks():
            for i in range(block.size):matched_choices[block.a+i]=fm_choices[block.b+i]
        for i,choice in enumerate(pc_choices):
            reference=matched_choices.get(i)
            for index,label in enumerate(choice['labels'][:choice['count']]):
                translation=reference['korean_labels'][index] if reference else None
                if translation is None:
                    candidates=global_label[norm(label['text'])]
                    if len({x['text'] for x in candidates})==1:translation=candidates[0]
                if translation is None:
                    missing.append(dict(kind='choice_label',command=choice['command_offset'],choice_index=index+1,japanese=label['text']));continue
                rows.append(dict(kind='choice_label',active=True,original_command=choice['command_offset'],choice_index=index+1,
                                 original_start=label['start'],original_end_exclusive=label['end_exclusive'],japanese=label['text'],
                                 korean_segments=[translation],correspondence=dict(basis='ordered exact choice group' if reference else 'unique exact label translation')))
        font_adaptations=[]
        for row in rows:
            for segment in row['korean_segments']:
                text=segment['text']
                adjusted=text.replace('ー','-').replace('？','?').replace('！','!')
                adjusted=adjusted.replace('응큿','응크읏')
                adjusted=adjusted.replace('(美)','').replace('(子)','').replace('美子','요시코')
                if adjusted!=text:
                    segment['reference_text_before_font_adaptation']=text
                    segment['text']=adjusted
                    font_adaptations.append(dict(command=row['original_command'],before=text,after=adjusted,
                         reason='Selected 2350-syllable font lacks these characters; preserve pronunciation/meaning with supported text'))
        save(BASE/'scenario_alignment'/(path.name+'.json'),dict(source_hashes=dict(japanese=hash_bytes(raw)),records=rows,conflicts=[],unmatched=missing,font_adaptations=font_adaptations))
        summaries.append(dict(file=path.name,display_total=len(source),display_matched=sum(r['kind']=='display' for r in rows),
                              active_choice_total=sum(c['count'] for c in pc_choices),choice_matched=sum(r['kind']=='choice_label' for r in rows),
                              unmatched=len(missing)))
        unmatched.extend(dict(file=path.name,**r) for r in missing)
    save(BASE/'scenario_alignment/summary.json',dict(files=summaries,unmatched=unmatched,fm_conflicts=fm_conflicts))
    print('FM conflicts',len(fm_conflicts),'PC unmatched',len(unmatched),dict(Counter(x['kind'] for x in unmatched)))
    print('PC matched displays',sum(x['display_matched'] for x in summaries),'of',sum(x['display_total'] for x in summaries))
    print('PC matched choices',sum(x['choice_matched'] for x in summaries),'of',sum(x['active_choice_total'] for x in summaries))


if __name__=='__main__':main()
