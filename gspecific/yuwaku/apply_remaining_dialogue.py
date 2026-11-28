"""Build and deploy the remaining 40 PC-98 scenario translation files."""
import argparse
import json
import shutil

from .align_openings import BASE, ROOT, TABLE
from .align_remaining_dialogue import EXISTING
from .build_opening_patch import build, digest
from .parse_control_flow import save

BACKUP=BASE/'runtime_backup_scenarios_v1'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--deploy',action='store_true')
    args=parser.parse_args()
    summary=json.loads((BASE/'scenario_alignment/summary.json').read_text(encoding='utf-8'))
    assert not summary['unmatched'] and not summary['fm_conflicts']
    inverse={v:k for k,v in json.loads(TABLE.read_text(encoding='utf-8-sig')).items()}
    names=[p.name for p in sorted((ROOT/'jpn-pc98/YUWAKU').glob('N_*.BIN')) if p.name not in EXISTING]
    assert len(names)==40
    runtime=ROOT/'kor-pc98-dosbox-x/YUWAKU'
    untouched={p.name:digest(p.read_bytes()) for p in runtime.iterdir() if p.is_file() and p.name not in names}
    manifest_path=BASE/'scenario_patch_manifest.json'
    previous=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else None
    outputs={}
    for name in names:
        outputs[name]=build(name,inverse,BASE/'scenario_alignment'/(name+'.json'))
    for name,(output,record) in outputs.items():
        current=(runtime/name).read_bytes()
        allowed={record['source_sha256'],record['output_sha256']}
        if previous:allowed.update(r['output_sha256'] for r in previous['files'] if r['file']==name)
        if digest(current) not in allowed:raise ValueError('Unrecognized runtime edits: '+name)
    if args.deploy:
        BACKUP.mkdir(exist_ok=True)
        for name in names:
            if not (BACKUP/name).exists():shutil.copy2(runtime/name,BACKUP/name)
    for name,(output,record) in outputs.items():
        (ROOT/'kor-pc98/YUWAKU'/name).write_bytes(output)
        if args.deploy:
            shutil.copy2(ROOT/'kor-pc98/YUWAKU'/name,runtime/name)
            assert (runtime/name).read_bytes()==output
        assert digest((ROOT/'jpn-pc98/YUWAKU'/name).read_bytes())==record['source_sha256']
    for name,sha in untouched.items():assert digest((runtime/name).read_bytes())==sha
    save(manifest_path,dict(method='FM translation reuse plus documented PC-specific adaptations; appended records preserve original command offsets',
        deployed=args.deploy,files=[r for _,r in outputs.values()],backup=str(BACKUP),
        runtime_verified=False,font_table_sha256=digest(TABLE.read_bytes()),
        protected_runtime_files_verified=len(untouched)))
    print('Files:',len(outputs),'displays:',sum(r['patched_displays'] for _,r in outputs.values()),
          'choice labels:',sum(r['patched_choice_labels'] for _,r in outputs.values()),
          'largest:',max((r['output_size'],r['file']) for _,r in outputs.values()))
    print('Deployed:',args.deploy,'other runtime files unchanged:',len(untouched))


if __name__=='__main__':main()
