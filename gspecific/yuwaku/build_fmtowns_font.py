"""Compose FM TOWNS Hangul into the existing anex86 bitmap layout."""
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageDraw

from .paths import ROOT
from .paths import TABLE

def glyph(font, engine, ch):
    n = ord(ch) - 0xAC00
    initial, rem = divmod(n, 588)
    vowel, final = divmod(rem, 28)
    variant = engine[(0x298D if final else 0x2978) + vowel]
    ids = [1 + variant * 20 + initial,
           0xA1 + (int(bool(final)) * 2 + int(initial not in (0, 15))) * 22 + vowel]
    if final:
        ids.append(0xF8 + engine[0x29A2 + vowel] * 28 + final)
    data = bytes([font[ids[0]*32+i] | font[ids[1]*32+i] |
                  (font[ids[2]*32+i] if final else 0) for i in range(32)])
    # Each scanline has left and right bytes, MSB first; set bit is ink.
    im = Image.new('1', (16,16), 1)
    for y in range(16):
        for x in range(16):
            im.putpixel((x,y), not bool(data[y*2+x//8] & (0x80 >> (x%8))))
    return im

def position(code):
    hi, lo = bytes.fromhex(code)
    row = (hi - (0x81 if hi < 0xA0 else 0xC1)) * 2 + 0x21
    if lo >= 0x9F:
        row += 1
        col = lo - 0x7E
    else:
        col = lo - (0x1F if lo < 0x7F else 0x20)
    return (row-0x20)*16, col*16

def main():
    base = Image.open(ROOT/'ThinDungGeunMo.bmp')
    assert base.mode == '1' and base.size == (2048,2048)
    out = base.copy()
    font = (ROOT/'fmtown-extracted/kor/HAN16.FNT').read_bytes()
    engine = (ROOT/'fmtown-extracted/kor/TMB.COM').read_bytes()
    table = json.loads(TABLE.read_text(encoding='utf-8-sig'))
    entries = [(code,ch) for code,ch in table.items() if len(ch)==1 and 0xAC00<=ord(ch)<=0xD7A3]
    assert len(entries)==2350
    mask = Image.new('1',base.size,0)
    for code,ch in entries:
        x,y = position(code)
        assert 0<=x<=2032 and 0<=y<=2032
        out.paste(glyph(font,engine,ch),(x,y))
        mask.paste(1,(x,y,x+16,y+16))
    from PIL import ImageChops
    assert ImageChops.logical_and(ImageChops.difference(base,out),ImageChops.logical_xor(mask, Image.new('1',base.size,1))).getbbox() is None
    target=ROOT/'yuwaku.bmp'
    out.save(target)
    reread=Image.open(target)
    assert reread.mode=='1' and reread.tobytes()==out.tobytes()
    sample=Image.new('RGB',(640,144),'white')
    draw=ImageDraw.Draw(sample)
    for row,text in enumerate(['\uac00\uac01\uac04\uac08\uac10\uac15\ub098\ub2e4\ub77c\ub9c8\ubc14\uc0ac\uc544\uc790\ucc28\uce74\ud0c0\ud30c\ud558',
                                '\uc720\ud639 \uc624\ub9c8\ucf00 \uce74\ub098\uba54 \uc544\uc2a4\uce74 \ubbf8\ud0a4']):
        for j,ch in enumerate(text):
            if ch==' ': continue
            sample.paste(glyph(font,engine,ch).resize((32,32),Image.Resampling.NEAREST).convert('RGB'),(j*32,row*72+24))
    sample.save(ROOT/'reverse/yuuwaku/yuwaku_font_preview.png')
    manifest=dict(output=str(target),hangul_replaced=len(entries),size=list(out.size),mode=out.mode,
                  source='fmtown-extracted/kor/HAN16.FNT',base='ThinDungGeunMo.bmp',
                  non_hangul_pixels_preserved=True,sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    (ROOT/'reverse/yuuwaku/yuwaku_font.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(manifest,indent=2))

if __name__=='__main__':
    main()
