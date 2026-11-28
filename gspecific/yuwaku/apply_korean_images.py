"""Apply five FM Korean graphics to PC-98, retaining PC-98 palettes."""
import hashlib
import json
from pathlib import Path
import shutil

from PIL import Image
from .decode_images import BASE, ROOT, codec, decode_emulated, save_json

NAMES = ('D3.DA1', 'ED_2.DA1', 'F2_5.DA1', 'G_001.DA1', 'G_002.DA1')
BACKUP = BASE / 'runtime_backup_images_v1'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    manifest_path = BASE/'image_patch_manifest.json'
    old = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else None
    for engine in ('CINEMA.BIN', 'MB3N.BIN'):
        assert (ROOT/'jpn-pc98/YUWAKU'/engine).read_bytes() == (ROOT/'kor-pc98-dosbox-x/YUWAKU'/engine).read_bytes()
    prepared = []
    for name in NAMES:
        original = (ROOT/'jpn-pc98/YUWAKU'/name).read_bytes()
        reference = (ROOT/'fmtown-extracted/kor'/name).read_bytes()
        oh, rh = codec.parse_header(original), codec.parse_header(reference)
        assert original[8:15] == reference[8:15], 'Placement/dimensions differ'
        assert oh.has_palette and rh.has_palette and len(reference) < 65536
        output = bytearray(reference)
        output[16:40] = original[16:40]
        output = bytes(output)
        decoded = decode_emulated(output)
        published = codec.decode_da1(output)
        assert decoded == published['pixels']
        reference_png = ROOT/'image-fmtown/png/kor'/(Path(name).stem+'.kor.png')
        with Image.open(reference_png) as image:
            assert image.size == (oh.width_bytes*8, oh.height)
            assert image.tobytes() == decoded
        runtime = (ROOT/'kor-pc98-dosbox-x/YUWAKU'/name).read_bytes()
        allowed = {sha(original), sha(output)}
        if old:
            allowed.update(r['output_sha256'] for r in old['files'] if r['file']==name)
        if sha(runtime) not in allowed:
            raise ValueError('Unrecognized runtime changes: '+name)
        palette_changes = [i for i in range(16,40) if output[i]!=reference[i]]
        record = dict(file=name,source='fmtown-extracted/kor/'+name,
                      original_sha256=sha(original),reference_sha256=sha(reference),
                      output_sha256=sha(output),original_size=len(original),output_size=len(output),
                      width=oh.width_bytes*8,height=oh.height,x_offset_bytes=oh.x_off,y_offset_scanlines=oh.y_off,
                      original_mode=f'{oh.mode:02X}',output_mode=f'{rh.mode:02X}',
                      palette_policy='preserve PC-98 original',palette_adjusted_offsets=palette_changes,
                      pixel_reference_match=True,original_pc98_engine_decode_verified=True,
                      published_decoder_match=True,pixels_sha256=sha(decoded))
        prepared.append((name,output,decoded,published['palette'],record))
    BACKUP.mkdir(exist_ok=True)
    for name,output,pixels,palette,record in prepared:
        runtime = ROOT/'kor-pc98-dosbox-x/YUWAKU'/name
        if not (BACKUP/name).exists():
            shutil.copy2(runtime,BACKUP/name)
        directory = ROOT/'binary_inputs-pc98/YUWAKU'/name
        directory.mkdir(parents=True,exist_ok=True)
        artifact = directory/(Path(name).stem+'.kor.DA1')
        artifact.write_bytes(output)
        (ROOT/'kor-pc98/YUWAKU'/name).write_bytes(output)
        shutil.copy2(ROOT/'kor-pc98/YUWAKU'/name,runtime)
        png = ROOT/'image-pc98/png'/(Path(name).stem+'.kor.png')
        image=Image.frombytes('P',(record['width'],record['height']),pixels)
        flat=[v for rgb in palette for v in rgb]
        image.putpalette(flat+[0]*(768-len(flat)))
        image.save(png)
        with Image.open(png) as check:
            assert check.tobytes()==pixels and check.getpalette()[:48]==flat
        record.update(binary_input=str(artifact.relative_to(ROOT)),png=str(png.relative_to(ROOT)))
        meta=ROOT/'image-pc98'/name/(Path(name).stem+'.meta.json')
        content=json.loads(meta.read_text(encoding='utf-8'))
        content['versions']['kor']=dict(record,source=str(artifact.relative_to(ROOT)),palette=palette)
        save_json(meta,content)
        assert runtime.read_bytes() == output
        assert sha((ROOT/'jpn-pc98/YUWAKU'/name).read_bytes()) == record['original_sha256']
    save_json(manifest_path,dict(method='FM Korean compressed graphics, PC-98 placement/palettes retained',
        files=[r for *_,r in prepared],backup=str(BACKUP),runtime_verified=False))
    for *_,record in prepared:
        print(record['file'],record['original_size'],'->',record['output_size'],
              'palette adaptations',record['palette_adjusted_offsets'])


if __name__=='__main__':
    main()
