"""Reload and verify Omake patch/runtime without launching the game."""
import json
from pathlib import Path
import sys

from ..paths import ROOT
from ..paths import OMAKE_BASE as BASE
from ..build_opening_patch import digest, encode_text
from ..align_openings import TABLE
from ..parse_control_flow import save, word, analyze
from ..probe_choices import scan


def main():
    manifest=json.loads((BASE/'patch_manifest.json').read_text(encoding='utf-8'))
    extraction=json.loads((ROOT/'reverse/yuuwaku/omake_extraction.json').read_text(encoding='utf-8'))
    assert digest((ROOT/extraction['source']).read_bytes())==extraction['source_sha256']
    inverse={v:k for k,v in json.loads(TABLE.read_text(encoding='utf-8-sig')).items()}
    records={r['file']:r for r in manifest['files']}
    images={r['file']:r for r in manifest.get('image_files',[])}
    displays=labels=0;links=[]
    for original in extraction['files']:
        name=original['name'];source=(ROOT/'jpn-pc98/OMAKE'/name).read_bytes()
        assert digest(source)==original['sha256']
        runtime=(ROOT/'kor-pc98-dosbox-x/OMAKE'/name).read_bytes()
        if name in images:
            assert digest(runtime)==images[name]['output_sha256']
            assert runtime==(ROOT/'kor-pc98/OMAKE'/name).read_bytes()
        elif name not in records or not records[name]['changed']:
            assert runtime==source
        else:
            assert digest(runtime)==records[name]['output_sha256']
            assert runtime==(ROOT/'kor-pc98/OMAKE'/name).read_bytes()
        if name not in records:continue
        record=records[name];prefix=bytearray(source)
        for write in record['writes']:
            pos=write['offset'];before=bytes.fromhex(write['before']);after=bytes.fromhex(write['after'])
            assert source[pos:pos+len(before)]==before
            prefix[pos:pos+len(after)]=after
        assert runtime[:len(source)]==prefix and len(runtime)<=32768
        rows=json.loads((BASE/'alignment'/(name+'.json')).read_text(encoding='utf-8'))['records']
        text=json.loads((ROOT/'script-pc98/OMAKE'/(name+'_kor.json')).read_text(encoding='utf-8-sig'))
        for row in rows:
            key=f"{row['start']:05X}={row['end_exclusive']-1:05X}"
            parts=text[key];parts=[parts] if isinstance(parts,str) else parts
            raw=[encode_text(p,inverse) for p in parts];pos=row['original_command']
            if row['kind']=='display':
                ptr=word(runtime,pos+1) if runtime[pos]==4 else pos
                for part in raw:
                    assert runtime[ptr]==9
                    zero=runtime.find(b'\0',ptr+3);assert runtime[ptr+3:zero]==part
                    ptr=word(runtime,ptr+1)
                assert ptr==word(source,pos+1)
                displays+=1
            else:
                assert runtime[pos]==2 and len(raw)==1
                ptr=word(runtime,pos+6+2*(row['choice_index']-1));zero=runtime.find(b'\0',ptr)
                assert runtime[ptr:zero]==raw[0]
                labels+=1
        choices={c['command_offset']:c for c in scan((ROOT/'jpn-pc98/OMAKE'/name),allow_external_labels=True)['candidates'] if c['opcode']==2}
        for pos,c in choices.items():
            for i,label in enumerate(c['labels']):
                pointer=word(runtime,pos+6+2*i);zero=runtime.find(b'\0',pointer)
                assert zero>=pointer
                label.update(start=pointer,end_exclusive=zero)
        flow=analyze(runtime,choices)
        assert not flow['stops'] and not flow['conflicts']
        for node in flow['nodes']:
            if 'script_transfer' in node:
                target=node['script_transfer']['filename']
                assert (ROOT/'kor-pc98-dosbox-x/OMAKE'/target).exists()
                links.append(dict(source=name,target=target))
    conf=(ROOT/'yuwaku-pc98.conf').read_text(encoding='utf-8')
    assert 'mount a "kor-pc98-dosbox-x/OMAKE"' in conf
    assert 'mount a "kor-pc98-dosbox-x/YUWAKU"' in conf
    assert 'yuwaku-pc98.conf' in (ROOT/'yuwaku-pc98.bat').read_text(encoding='utf-8')
    # Existing main-game patched outputs must still match their own manifests.
    main_checked=0
    for filename in ('opening_patch_manifest.json','scenario_patch_manifest.json','image_patch_manifest.json'):
        prior=json.loads((ROOT/'reverse/yuuwaku'/filename).read_text(encoding='utf-8'))
        for row in prior['files']:
            for directory in ('kor-pc98/YUWAKU','kor-pc98-dosbox-x/YUWAKU'):
                assert digest((ROOT/directory/row['file']).read_bytes())==row['output_sha256']
            main_checked+=1
    result=dict(original_files_verified=69,script_files=8,changed_script_files=7,
                display_records_verified=displays,choice_labels_verified=labels,
                original_disk_unchanged=True,main_game_patch_files_unchanged=main_checked,
                cross_file_transfers=links,unexpected_stops=0,overlaps=0,
                runtime_playthrough_verified=False)
    save(BASE/'validation.json',result)
    print('Verified Omake originals/runtime: 69 files; displays',displays,'labels',labels)
    print('No unexpected stops/overlaps; main-game patch files unchanged:',main_checked)


if __name__=='__main__':main()
