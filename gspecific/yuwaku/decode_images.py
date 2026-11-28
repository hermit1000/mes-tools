from pathlib import Path
import sys,struct
from .paths import ROOT
sys.path.insert(0,str(ROOT/'Temptation-EnglishPatchFMTowns/custom_images_tools'))
import da1_codec as codec
from unicorn import Uc,UC_ARCH_X86,UC_MODE_16
from unicorn.x86_const import *
from collections import Counter
import hashlib
import json
from PIL import Image

from .paths import BASE


def digest(data):
 return hashlib.sha256(data).hexdigest()


def save_json(path, value):
 path.parent.mkdir(parents=True, exist_ok=True)
 with path.open('w', encoding='utf-8', newline='\r\n') as stream:
  stream.write(json.dumps(value, ensure_ascii=False, indent=2)+'\n')

def decode_emulated(data):
 assert len(data)<65536
 h=codec.parse_header(data);u=Uc(UC_ARCH_X86,UC_MODE_16);u.mem_map(0,0x200000);u.mem_write(0,(ROOT/'jpn-pc98/YUWAKU/CINEMA.BIN').read_bytes());u.mem_write(0x20000,data)
 u.reg_write(UC_X86_REG_CS,0);u.reg_write(UC_X86_REG_SS,0x7000);u.reg_write(UC_X86_REG_EFLAGS,2)
 offset=0x10+(24 if h.has_palette else 0);lengths=struct.unpack_from('<4H',data,offset);pos=offset+8
 for i,length in enumerate(lengths):
  u.mem_write(0xbad8+4*i,struct.pack('<HH',pos&15,0x2000+(pos>>4)));u.mem_write(0x408+2*i,struct.pack('<H',0x4000+0x800*i));pos+=length
 def call(addr):
  u.reg_write(UC_X86_REG_SP,0xfffc);u.mem_write(0x7fffc,b'\x00\x07');u.emu_start(addr,0x700,count=2000000)
  assert u.reg_read(UC_X86_REG_IP)==0x700,hex(u.reg_read(UC_X86_REG_IP))
 if not h.byte_step:call(0xf870)
 for col in range(h.width_bytes if h.byte_step else h.width_bytes//2):
  di=h.y_off*80+h.x_off+col*(1 if h.byte_step else 2);u.mem_write(0xbae8,struct.pack('<H',di));call(0xf2b1 if h.byte_step else 0xbc08)
 planes=[bytes(u.mem_read(0x40000+i*0x8000,0x8000)) for i in range(4)];out=bytearray(h.width_bytes*8*h.height)
 for y in range(h.height):
  for x in range(h.width_bytes*8):
   off=(h.y_off+y)*80+h.x_off+x//8;mask=128>>(x%8);out[y*h.width_bytes*8+x]=sum((1<<p) for p in range(4) if planes[p][off]&mask)
 return bytes(out)


def read_omake():
 b=(ROOT/'backup/Yuuwaku (Omake disk).hdm').read_bytes()
 bps=struct.unpack_from('<H',b,11)[0]; spc=b[13]
 reserved=struct.unpack_from('<H',b,14)[0]; fats=b[16]
 roots=struct.unpack_from('<H',b,17)[0]; spf=struct.unpack_from('<H',b,22)[0]
 fat=b[reserved*bps:(reserved+spf)*bps]
 root=(reserved+fats*spf)*bps
 data=root+((roots*32+bps-1)//bps)*bps
 files={}
 for offset in range(root,root+roots*32,32):
  entry=b[offset:offset+32]
  if entry[0]==0: break
  if entry[0]==0xe5 or entry[11]&0x18: continue
  name=entry[:8].decode('ascii').rstrip(); ext=entry[8:11].decode('ascii').rstrip()
  name+=('.'+ext if ext else '')
  if not name.endswith('.DA1'): continue
  cluster=struct.unpack_from('<H',entry,26)[0]; size=struct.unpack_from('<I',entry,28)[0]
  raw=bytearray(); seen=set()
  while 2<=cluster<0xff8:
   assert cluster not in seen
   seen.add(cluster); start=data+(cluster-2)*spc*bps
   raw.extend(b[start:start+spc*bps])
   value=int.from_bytes(fat[cluster*3//2:cluster*3//2+2],'little')
   cluster=value>>4 if cluster&1 else value&0xfff
  assert len(raw)>=size
  files[name]=bytes(raw[:size])
 return files


def main():
 cache={}; results=[]; counts=Counter(); mismatches=[]
 def decoded(raw):
  key=digest(raw)
  if key not in cache:
   header=codec.parse_header(raw)
   pixels=decode_emulated(raw)
   palette=codec.parse_palette(raw) if header.has_palette else None
   inherited_palette=palette is None
   if inherited_palette:
    # There is no single correct RGB image without the calling scene palette.
    # Preserve indices exactly, and explicitly mark the grayscale preview.
    palette=[(i*17,i*17,i*17) for i in range(16)]
   independent=None
   if not header.byte_step:
    other=codec.decode_da1(raw)
    independent=pixels==other['pixels']
    if not independent: mismatches.append(key)
   cache[key]=dict(pixels=pixels,palette=palette,w=header.width_bytes*8,h=header.height,
                   x_off=header.x_off,y_off=header.y_off,mode=header.mode,
                   byte_step=header.byte_step,public_decoder_agrees=independent)
   cache[key]['palette_source']='diagnostic grayscale; runtime palette inherited' if inherited_palette else 'embedded'
  return cache[key]
 versions=[('pc98-jpn','jpn-pc98/YUWAKU','image-pc98','jpn'),
           ('fmtown-jpn','fmtown-extracted/jpn','image-fmtown','jpn'),
           ('fmtown-kor','fmtown-extracted/kor','image-fmtown','kor')]
 for version,source,output,language in versions:
  files=sorted((ROOT/source).glob('*.DA1'))
  for index,path in enumerate(files,1):
   raw=path.read_bytes()
   record=dict(version=version,source=str(path.relative_to(ROOT)),source_sha256=digest(raw))
   try:
    d=decoded(raw)
    directory=ROOT/output/path.name
    directory.mkdir(parents=True,exist_ok=True)
    png=directory/(path.stem+'.'+language+'.png')
    image=Image.frombytes('P',(d['w'],d['h']),d['pixels'])
    palette=[v for rgb in d['palette'] for v in rgb]
    image.putpalette(palette+[0]*(768-len(palette)))
    image.save(png)
    with Image.open(png) as check:
     assert check.size==(d['w'],d['h']) and check.tobytes()==d['pixels']
     assert check.getpalette()[:48]==palette
    record.update(status='decoded',png=str(png.relative_to(ROOT)),width=d['w'],height=d['h'],
                  x_offset_bytes=d['x_off'],y_offset_scanlines=d['y_off'],mode_hex=f"{d['mode']:02X}",
                  byte_stepping=d['byte_step'],pixels_sha256=digest(d['pixels']),
                  palette_source=d['palette_source'],
                  public_decoder_agrees=d['public_decoder_agrees'],palette=d['palette'])
    meta=directory/(path.stem+'.meta.json')
    value=json.loads(meta.read_text(encoding='utf-8')) if meta.exists() else dict(versions={})
    value['versions'][language]=record
    save_json(meta,value)
    counts[version]+=1
   except Exception as error:
    record.update(status='failed',error=str(error))
   results.append(record)
   if index%50==0 or index==len(files):
    print(version,index,'/',len(files),'decoded',counts[version],flush=True)
 # Omake pixels are decoded in memory for comparison only, not mixed into exports.
 omake=[]
 for name,raw in sorted(read_omake().items()):
  item=dict(file=name,source_size=len(raw),comparisons={})
  try:
   d=decoded(raw)
   for version,source,_,_ in versions:
    path=ROOT/source/name
    if not path.exists():
     item['comparisons'][version]=dict(present=False)
     continue
    other=path.read_bytes(); reference=decoded(other)
    same_size=(d['w'],d['h'])==(reference['w'],reference['h'])
    item['comparisons'][version]=dict(present=True,byte_identical=raw==other,
      same_dimensions=same_size,palette_equal=d['palette']==reference['palette'],
      pixel_indices_equal=d['pixels']==reference['pixels'] if same_size else False,
      different_index_pixels=sum(a!=b for a,b in zip(d['pixels'],reference['pixels'])) if same_size else None)
  except Exception as error: item['error']=str(error)
  omake.append(item)
 failures=[r for r in results if r['status']!='decoded']
 report=dict(decoder='Unicorn emulation of original PC-98 CINEMA.BIN DA1 plane routines; zero-initialized planes',
   engine_sha256=digest((ROOT/'jpn-pc98/YUWAKU/CINEMA.BIN').read_bytes()),
   standard_entry='BC08 with F870 stream alignment',byte_step_entry='F2B1',
   counts=dict(counts),unique_decoded_sources=len(cache),public_decoder_mismatches=mismatches,
   results=results,failures=failures,omake_comparison=omake)
 save_json(BASE/'image_decode_report.json',report)
 print('COMPLETE',dict(counts),'failures',len(failures),'public disagreements',len(mismatches),flush=True)
 from organize_pngs import main as organize_pngs
 organize_pngs()


if __name__=='__main__':
 main()
