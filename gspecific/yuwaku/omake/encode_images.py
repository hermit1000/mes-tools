"""Encode user-edited Omake PNGs without repainting or altering their RGB pixels."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

from ..paths import ROOT
from ..paths import OMAKE_BASE as BASE
from ..decode_images import codec,decode_emulated,save_json


def digest(data):return hashlib.sha256(data).hexdigest()


def main():
    records=[]
    for source in sorted((ROOT/'jpn-pc98/OMAKE').glob('*.DA1')):
        directory=ROOT/'binary_inputs-pc98/OMAKE'/source.name
        png=directory/(source.stem+'.kor.png')
        if not png.exists():continue
        original=source.read_bytes();header=codec.parse_header(original);palette=codec.parse_palette(original)
        assert palette is not None
        image=Image.open(png).convert('RGBA')
        assert image.size==(header.width_bytes*8,header.height)
        assert image.getchannel('A').getextrema()==(255,255),'DA1 does not carry PNG alpha'
        rgb=image.convert('RGB');pixels=list(rgb.getdata())
        lookup={color:palette.index(color) for color in palette}
        assert set(pixels)<=set(lookup),'PNG includes colors outside the original palette'
        artifact=directory/(source.stem+'.kor.DA1')
        prior=artifact.read_bytes() if artifact.exists() else original
        baseline=decode_emulated(prior)
        # Retain index identity where duplicate RGB palette entries exist.
        indexed=bytes(baseline[i] if palette[baseline[i]]==color else lookup[color]
                      for i,color in enumerate(pixels))
        output=codec.encode_da1(indexed,palette,header.x_off,header.y_off,header.width_bytes,header.height,mode=0x8F)
        assert len(output)<65536
        assert codec.decode_da1(output)['pixels']==indexed
        assert decode_emulated(output)==indexed
        backup=BASE/'encoded_image_backups';backup.mkdir(exist_ok=True)
        old=backup/(source.stem+'.'+digest(prior)[:12]+'.DA1')
        if not old.exists():old.write_bytes(prior)
        artifact.write_bytes(output)
        preview=Image.frombytes('P',image.size,indexed)
        flat=[v for color in palette for v in color];preview.putpalette(flat+[0]*(768-len(flat)))
        assert preview.convert('RGB').tobytes()==rgb.tobytes()
        preview.save(directory/(source.stem+'.kor.indexed.png'))
        preview.save(ROOT/'image-pc98-omake/png'/(source.stem+'.kor.png'))
        records.append(dict(file=source.name,png=str(png.relative_to(ROOT)),png_sha256=digest(png.read_bytes()),
             artifact=str(artifact.relative_to(ROOT)),output_sha256=digest(output),output_size=len(output),
             previous_binary_sha256=digest(prior),pixels_sha256=digest(indexed),
             source_sha256=digest(original),edited_rgb_pixels_preserved=True,original_palette_preserved=True))
        print(source.name,'encoded',len(output),'bytes; edited RGB pixels preserved')
    save_json(BASE/'image_encoding.json',dict(files=records))


if __name__=='__main__':main()
