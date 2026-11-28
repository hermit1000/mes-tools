"""Independent PC-98 Omake text patch and DOSBox-X runtime setup."""
import argparse
from collections import defaultdict
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

from ..paths import ROOT
from ..paths import OMAKE_BASE as BASE
from ..align_remaining_dialogue import norm
from ..align_openings import TABLE
from ..build_opening_patch import encode_text, append_displays
from ..parse_control_flow import analyze, save, word
from ..probe_choices import scan

SOURCE=ROOT/'jpn-pc98/OMAKE'
EDIT=ROOT/'script-pc98/OMAKE'
OUTPUT=ROOT/'kor-pc98/OMAKE'
RUNTIME=ROOT/'kor-pc98-dosbox-x/OMAKE'
FM_FILES={'N_ASUKA1.BIN':'N_KOEN_2.BIN','N_ASUKA2.BIN':'N_HOTE_4.BIN',
          'N_ERI.BIN':'N_GAME_6.BIN','N_KANAME.BIN':'N_CITY_1.BIN',
          'N_MAO.BIN':'N_BUNNY5.BIN','N_MIKI.BIN':'N_BUNNY8.BIN'}


def digest(data):return hashlib.sha256(data).hexdigest()


def parse(path):
    data=path.read_bytes()
    candidates={c['command_offset']:c for c in scan(path,allow_external_labels=True)['candidates'] if c['opcode']==2}
    flow=analyze(data,candidates)
    assert not flow['stops'] and not flow['conflicts'],path.name
    return data,flow,candidates


def editable(name,suffix,value):
    path=EDIT/(name+'_'+suffix+'.json')
    if not path.exists():save(path,value)
    result=json.loads(path.read_text(encoding='utf-8-sig'))
    assert set(result)==set(value),str(path)
    if suffix=='jpn':assert result==value,str(path)
    return result


def align(name,references,global_text,overrides):
    raw,flow,choices=parse(SOURCE/name)
    nodes=[n for n in flow['nodes'] if 'text_start' in n]
    original=[raw[n['text_start']:n['text_end_exclusive']].decode('cp932') for n in nodes]
    matched={};reference_name=FM_FILES.get(name)
    if reference_name:
        refs=[r for r in references[reference_name] if r['kind']=='display']
        blocks=SequenceMatcher(None,[norm(t) for t in original],[norm(r['japanese']) for r in refs],autojunk=False).get_matching_blocks()
        for block in blocks:
            for offset in range(block.size):matched[block.a+offset]=refs[block.b+offset]
    rows=[]
    for index,(node,japanese) in enumerate(zip(nodes,original)):
        pos=node['offset'];key=f'{pos:04X}'
        manual=overrides['display'].get(name,{}).get(key)
        if index in matched:
            ref=matched[index]
            segments=[dict(s) for s in ref['korean_segments']]
            basis='ordered exact Japanese in '+reference_name
        elif manual is not None:
            manual=manual.replace('\\\\','\\')
            segments=[dict(text=manual,reference='omake_overrides.json')];basis='Omake-specific menu/return message'
        else:
            candidates=global_text[norm(japanese)]
            if len({tuple(s['text'] for s in r['korean_segments']) for r in candidates})==1:
                segments=[dict(s) for s in candidates[0]['korean_segments']];basis='unique exact FM speaker/control reference'
            else:raise ValueError(f'Unmatched {name}:{pos:04X}: {japanese!r}')
        for segment in segments:
            before=segment['text']
            after=before.replace('ー','-').replace('？','?').replace('！','!').replace('응큿','응크읏')
            if before!=after:segment['reference_text_before_font_adaptation']=before;segment['text']=after
        rows.append(dict(kind='display',original_command=pos,start=node['text_start'],end_exclusive=node['text_end_exclusive'],
                         japanese=japanese,korean_segments=segments,basis=basis))
    for node in flow['nodes']:
        if node['opcode']!=2 or not node['size']:continue
        choice=choices[node['offset']]
        source_labels=[norm(x['text']) for x in choice['labels'][:choice['count']]]
        candidates=[r for r in references.get(reference_name,[]) if r['kind']=='choice' and [norm(x) for x in r['japanese_labels']]==source_labels]
        manual=overrides['choices'].get(name,{}).get(f"{node['offset']:04X}")
        if candidates:
            assert len({tuple(k['text'] for k in r['korean_labels']) for r in candidates})==1
            translated=[dict(x) for x in candidates[0]['korean_labels']]
        else:
            assert manual is not None and len(manual)==choice['count']
            translated=[dict(text=text.replace('\\\\','\\'),reference='omake_overrides.json') for text in manual]
        for index,(label,ko) in enumerate(zip(choice['labels'][:choice['count']],translated)):
            rows.append(dict(kind='choice_label',original_command=node['offset'],choice_index=index+1,
                             start=label['start'],end_exclusive=label['end_exclusive'],japanese=label['text'],
                             korean_segments=[ko],basis='FM choice reference' if candidates else 'Omake menu'))
    save(BASE/'alignment'/(name+'.json'),dict(source_sha256=digest(raw),reference_file=reference_name,records=rows))
    return raw,flow,choices,rows


def build(name,references,global_text,overrides,inverse):
    raw,flow,choices,rows=align(name,references,global_text,overrides)
    jpn={};kor={}
    for r in rows:
        key=f"{r['start']:05X}={r['end_exclusive']-1:05X}"
        text=[s['text'] for s in r['korean_segments']]
        value=text[0] if len(text)==1 else text
        assert key not in kor or kor[key]==value
        jpn[key]=r['japanese'];kor[key]=value
    save(ROOT/'script_init-pc98/OMAKE'/(name+'_jpn.json'),jpn)
    editable(name,'jpn',jpn);kor=editable(name,'kor',kor)
    output=bytearray(raw);expected=bytearray(raw);writes=[];display_records=[];translated=0;labels=0
    for r in rows:
        key=f"{r['start']:05X}={r['end_exclusive']-1:05X}"
        parts=kor[key];parts=[parts] if isinstance(parts,str) else parts
        assert isinstance(parts,list) and parts and all(isinstance(t,str) for t in parts)
        encoded=[encode_text(text,inverse) for text in parts]
        if len(encoded)==1 and encoded[0]==raw[r['start']:r['end_exclusive']]:continue
        pos=r['original_command']
        if r['kind']=='display':
            assert raw[pos]==9
            target,records=append_displays(output,encoded,word(raw,pos+1))
            display_records.extend(records);field=pos;replacement=b'\x04'+target.to_bytes(2,'little');translated+=1
        else:
            assert raw[pos]==2 and len(encoded)==1
            field=pos+6+2*(r['choice_index']-1);target=len(output)
            output.extend(encoded[0]+b'\0');replacement=target.to_bytes(2,'little');labels+=1
        output[field:field+len(replacement)]=replacement
        expected[field:field+len(replacement)]=replacement
        writes.append(dict(offset=field,before=raw[field:field+len(replacement)].hex(),after=replacement.hex(),kind=r['kind']))
    assert len(output)<=32768 and output[:len(raw)]==expected
    for pos,c in choices.items():
        for index,label in enumerate(c['labels']):
            pointer=word(output,pos+6+2*index);zero=output.find(b'\0',pointer)
            assert zero>=pointer
            label.update(start=pointer,end_exclusive=zero)
    reparsed=analyze(bytes(output),choices)
    assert not reparsed['stops'] and not reparsed['conflicts']
    for record in display_records:
        pos=record['offset'];zero=output.find(b'\0',pos+3)
        assert output[pos+3:zero]==bytes.fromhex(record['raw_hex'])
        assert word(output,pos+1)==record['next_offset']
    # Verify editable display chains and label strings after serialization.
    for r in rows:
        key=f"{r['start']:05X}={r['end_exclusive']-1:05X}";parts=kor[key];parts=[parts] if isinstance(parts,str) else parts
        encoded=[encode_text(t,inverse) for t in parts];pos=r['original_command']
        if r['kind']=='display':
            ptr=word(output,pos+1) if output[pos]==4 else pos
            for part in encoded:
                assert output[ptr]==9
                end=output.find(b'\0',ptr+3);assert output[ptr+3:end]==part
                ptr=word(output,ptr+1)
            assert ptr==word(raw,pos+1)
        else:
            ptr=word(output,pos+6+2*(r['choice_index']-1));end=output.find(b'\0',ptr)
            assert output[ptr:end]==encoded[0]
    save(BASE/'flow'/(name+'.json'),reparsed)
    return bytes(output),dict(file=name,source_sha256=digest(raw),output_sha256=digest(output),source_size=len(raw),
        output_size=len(output),display_total=sum(r['kind']=='display' for r in rows),
        patched_displays=translated,patched_choice_labels=labels,changed=bytes(output)!=raw,writes=writes)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--deploy',action='store_true');args=parser.parse_args()
    main_paths=[p for d in ('jpn-pc98/YUWAKU','kor-pc98/YUWAKU','kor-pc98-dosbox-x/YUWAKU') for p in (ROOT/d).iterdir() if p.is_file()]
    main_paths.extend([ROOT/'yuwaku-pc98.bat',ROOT/'yuwaku-pc98.conf',ROOT/'ThinDungGeunMo.bmp'])
    protected={p:digest(p.read_bytes()) for p in main_paths}
    references={};global_text=defaultdict(list)
    for p in (ROOT/'reverse/yuuwaku/fm_dialogue_alignment').glob('N_*.json'):
        report=json.loads(p.read_text(encoding='utf-8'));name=p.stem
        assert digest((ROOT/'fmtown-extracted/jpn'/name).read_bytes())==report['japanese_sha256']
        assert digest((ROOT/'fmtown-extracted/kor'/name).read_bytes())==report['korean_sha256']
        references[name]=report['records']
        for r in report['records']:
            if r['kind']=='display':global_text[norm(r['japanese'])].append(r)
    overrides=json.loads((Path(__file__).parent.parent/'data/omake_overrides.json').read_text(encoding='utf-8'))
    inverse={v:k for k,v in json.loads(TABLE.read_text(encoding='utf-8-sig')).items()}
    outputs={p.name:build(p.name,references,global_text,overrides,inverse) for p in sorted(SOURCE.glob('N_*.BIN'))}
    image_report=BASE/'image_encoding.json'
    images=json.loads(image_report.read_text(encoding='utf-8'))['files'] if image_report.exists() else []
    assets={r['file']:(ROOT/r['artifact']).read_bytes() for r in images}
    for image in images:assert digest(assets[image['file']])==image['output_sha256']
    path=BASE/'patch_manifest.json';previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
    OUTPUT.mkdir(exist_ok=True)
    for name,(data,record) in outputs.items():
        if record['changed']:(OUTPUT/name).write_bytes(data)
    for name,data in assets.items():(OUTPUT/name).write_bytes(data)
    if args.deploy:
        RUNTIME.mkdir(exist_ok=True);backup=BASE/'runtime_backup_v1';backup.mkdir(exist_ok=True)
        for source in SOURCE.iterdir():
            if not source.is_file():continue
            target=RUNTIME/source.name
            expected=assets.get(source.name,outputs.get(source.name,(source.read_bytes(),None))[0])
            if target.exists():
                allowed={digest(source.read_bytes()),digest(expected)}
                if previous:allowed.update(r['output_sha256'] for r in previous['files'] if r['file']==source.name)
                allowed.update(r['previous_binary_sha256'] for r in images if r['file']==source.name)
                if previous:allowed.update(r['output_sha256'] for r in previous.get('image_files',[]) if r['file']==source.name)
                assert digest(target.read_bytes()) in allowed,'Unknown Omake runtime edits: '+source.name
        for source in SOURCE.iterdir():
            if not source.is_file():continue
            target=RUNTIME/source.name
            if source.name in assets or (source.name in outputs and outputs[source.name][1]['changed']):
                if not (backup/source.name).exists():shutil.copy2(target if target.exists() else source,backup/source.name)
                shutil.copy2(OUTPUT/source.name,target)
            elif not target.exists():shutil.copy2(source,target)
        for source in SOURCE.iterdir():
            if source.is_file():assert (RUNTIME/source.name).read_bytes()==assets.get(source.name,outputs.get(source.name,(source.read_bytes(),None))[0])
    for p,sha in protected.items():assert digest(p.read_bytes())==sha,str(p)
    save(path,dict(deployed=args.deploy,files=[r for _,r in outputs.values()],image_files=images,
        runtime=str(RUNTIME),source_files=69,changed_script_files=sum(r['changed'] for _,r in outputs.values()),
        main_game_files_unchanged=True,main_game_hashes_checked=len(protected),runtime_playthrough_verified=False))
    print('Omake scripts',len(outputs),'changed',sum(r['changed'] for _,r in outputs.values()),
          'displays',sum(r['display_total'] for _,r in outputs.values()),'choice labels',sum(r['patched_choice_labels'] for _,r in outputs.values()))
    print('Largest',max(r['output_size'] for _,r in outputs.values()),'bytes; deployed',args.deploy)


if __name__=='__main__':main()
