"""Audit all 45 deployed PC-98 scripts against editable translations and sources."""
import json

from .align_openings import BASE, ROOT, TABLE, NAMES
from .align_remaining_dialogue import EXISTING
from .build_opening_patch import encode_text, digest
from .parse_control_flow import analyze, save, word
from .probe_choices import scan


def main():
    inverse={v:k for k,v in json.loads(TABLE.read_text(encoding='utf-8-sig')).items()}
    manifests=[]
    for file in ('opening_patch_manifest.json','scenario_patch_manifest.json'):
        manifests.extend(json.loads((BASE/file).read_text(encoding='utf-8'))['files'])
    assert len(manifests)==45
    displays=labels=segments=0;max_size=0;stops=[]
    for manifest in manifests:
        name=manifest['file']
        original=(ROOT/'jpn-pc98/YUWAKU'/name).read_bytes();output=(ROOT/'kor-pc98/YUWAKU'/name).read_bytes()
        assert digest(original)==manifest['source_sha256']
        assert digest(output)==manifest['output_sha256']
        assert (ROOT/'kor-pc98-dosbox-x/YUWAKU'/name).read_bytes()==output
        assert len(output)<=32768
        prefix=bytearray(original)
        for write in manifest['prefix_writes']:
            p=write['offset'];old=bytes.fromhex(write['original_hex']);new=bytes.fromhex(write['replacement_hex'])
            assert original[p:p+len(old)]==old
            prefix[p:p+len(new)]=new
        assert output[:len(original)]==prefix
        special={'N_START.BIN':'startup_translation.json','N_LOAD_.BIN':'load_translation.json'}
        path=BASE/special[name] if name in special else BASE/('opening_alignment' if name in NAMES else 'scenario_alignment')/(name+'.json')
        alignment=json.loads(path.read_text(encoding='utf-8'))
        editable=json.loads((ROOT/'script-pc98/YUWAKU'/(name+'_kor.json')).read_text(encoding='utf-8-sig'))
        choices={c['command_offset']:c for c in scan(ROOT/'jpn-pc98/YUWAKU'/name)['candidates'] if c['opcode']==2}
        for pos,c in choices.items():
            for i,label in enumerate(c['labels']):
                pointer=word(output,pos+6+2*i);zero=output.find(b'\0',pointer)
                assert zero>=pointer
                label.update(start=pointer,end_exclusive=zero)
        flow=analyze(output,choices)
        assert not flow['conflicts']
        expected=[dict(offset=len(output),reason='target outside file')] if name=='N_LOAD_.BIN' else []
        assert flow['stops']==expected
        stops.extend(dict(file=name,**x) for x in flow['stops'])
        for row in alignment['records']:
            if not row['active']:continue
            key=f"{row['original_start']:05X}={row['original_end_exclusive']-1:05X}"
            text=editable[key];parts=[text] if isinstance(text,str) else text
            encoded=[encode_text(part,inverse) for part in parts]
            pos=row['original_command']
            if row['kind']=='display':
                assert output[pos]==4
                pointer=word(output,pos+1)
                for raw in encoded:
                    assert output[pointer]==9
                    zero=output.find(b'\0',pointer+3)
                    assert output[pointer+3:zero]==raw
                    pointer=word(output,pointer+1)
                    segments+=1
                assert pointer==word(original,pos+1)
                displays+=1
            else:
                assert len(encoded)==1 and output[pos]==2
                pointer=word(output,pos+6+2*(row['choice_index']-1));zero=output.find(b'\0',pointer)
                assert output[pointer:zero]==encoded[0]
                labels+=1
        max_size=max(max_size,len(output))
    images=json.loads((BASE/'image_patch_manifest.json').read_text(encoding='utf-8'))
    for image in images['files']:
        name=image['file'];output=(ROOT/'kor-pc98/YUWAKU'/name).read_bytes()
        assert digest(output)==image['output_sha256'] and (ROOT/'kor-pc98-dosbox-x/YUWAKU'/name).read_bytes()==output
        assert digest((ROOT/'jpn-pc98/YUWAKU'/name).read_bytes())==image['original_sha256']
    result=dict(script_files=45,translated_display_commands=displays,appended_display_segments=segments,
                translated_choice_labels=labels,largest_script_bytes=max_size,script_limit=32768,
                expected_unresolved_terminal_edges=stops,image_files_preserved=5,
                source_hashes_and_runtime_copies_verified=True,untouched_prefix_bytes_verified=True,
                runtime_playthrough_verified=False)
    save(BASE/'dialogue_validation.json',result)
    print(json.dumps(result))


if __name__=='__main__':main()
