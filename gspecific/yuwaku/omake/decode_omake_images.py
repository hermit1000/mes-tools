"""Decode Omake originals into a separate indexed PNG browsing folder."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

from ..paths import ROOT
from ..paths import OMAKE_BASE as BASE
from ..decode_images import codec, decode_emulated, save_json


def digest(data):return hashlib.sha256(data).hexdigest()


def main():
    source=ROOT/'jpn-pc98/OMAKE'
    output=ROOT/'image-pc98-omake'
    png_root=output/'png'
    png_root.mkdir(parents=True,exist_ok=True)
    extraction=json.loads((ROOT/'reverse/yuuwaku/omake_extraction.json').read_text(encoding='utf-8'))
    original_hashes={r['name']:r['sha256'] for r in extraction['files']}
    rows=[]
    for index,path in enumerate(sorted(source.glob('*.DA1')),1):
        raw=path.read_bytes()
        assert digest(raw)==original_hashes[path.name]
        header=codec.parse_header(raw)
        pixels=decode_emulated(raw)
        palette=codec.parse_palette(raw) if header.has_palette else None
        assert palette is not None,'Unexpected inherited palette'
        standard_match=None
        if not header.byte_step:
            standard_match=codec.decode_da1(raw)['pixels']==pixels
            assert standard_match
        flat=[v for rgb in palette for v in rgb]
        image=Image.frombytes('P',(header.width_bytes*8,header.height),pixels)
        image.putpalette(flat+[0]*(768-len(flat)))
        png=png_root/(path.stem+'.jpn.png')
        image.save(png)
        with Image.open(png) as check:
            assert check.size==(header.width_bytes*8,header.height)
            assert check.tobytes()==pixels and check.getpalette()[:48]==flat
        record=dict(source=str(path.relative_to(ROOT)),source_sha256=digest(raw),
                    png=str(png.relative_to(ROOT)),width=header.width_bytes*8,height=header.height,
                    x_offset_bytes=header.x_off,y_offset_scanlines=header.y_off,
                    mode_hex=f'{header.mode:02X}',byte_stepping=header.byte_step,
                    palette=palette,palette_source='embedded',pixels_sha256=digest(pixels),
                    decoder='original PC-98 DA1 routine emulation; compatible Omake format',
                    public_standard_decoder_matches=standard_match)
        directory=output/path.name
        directory.mkdir(exist_ok=True)
        save_json(directory/(path.stem+'.meta.json'),dict(versions=dict(jpn=record)))
        rows.append(record)
        if index%10==0:print('Decoded',index,'images',flush=True)
    assert len(rows)==46
    for record in rows:
        assert digest((ROOT/record['source']).read_bytes())==record['source_sha256']
        with Image.open(ROOT/record['png']) as check:
            assert digest(check.tobytes())==record['pixels_sha256']
    report=dict(source=str(source.relative_to(ROOT)),destination=str(output.relative_to(ROOT)),
                count=len(rows),byte_stepping=sum(r['byte_stepping'] for r in rows),failures=[],
                engine_sha256=digest((ROOT/'jpn-pc98/YUWAKU/CINEMA.BIN').read_bytes()),results=rows)
    save_json(BASE/'image_decode_report.json',report)
    print('Complete:',len(rows),'PNGs; byte-stepping',report['byte_stepping'],'failures 0',flush=True)


if __name__=='__main__':main()
