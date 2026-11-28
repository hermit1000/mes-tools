"""Extract the original Omake FAT12 disk without mixing it into the main game."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import struct

from .paths import ROOT
SOURCE=ROOT/'backup/Yuuwaku (Omake disk).hdm'
DESTINATION=ROOT/'jpn-pc98/OMAKE'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    image=SOURCE.read_bytes()
    bps=struct.unpack_from('<H',image,11)[0]
    spc=image[13]
    reserved=struct.unpack_from('<H',image,14)[0]
    fats=image[16]
    root_entries=struct.unpack_from('<H',image,17)[0]
    sectors=struct.unpack_from('<H',image,19)[0]
    sectors_per_fat=struct.unpack_from('<H',image,22)[0]
    assert (bps,spc,reserved,fats,root_entries,sectors,sectors_per_fat)==(1024,1,1,2,192,1232,2)
    assert len(image)==bps*sectors
    fat=image[reserved*bps:(reserved+sectors_per_fat)*bps]
    for index in range(1,fats):
        start=(reserved+index*sectors_per_fat)*bps
        assert image[start:start+len(fat)]==fat, 'FAT copies differ'
    root=(reserved+fats*sectors_per_fat)*bps
    data=root+((root_entries*32+bps-1)//bps)*bps
    cluster_bytes=bps*spc
    max_cluster=(len(image)-data)//cluster_bytes+1
    files=[]
    for offset in range(root,root+root_entries*32,32):
        entry=image[offset:offset+32]
        if entry[0]==0:break
        if entry[0]==0xE5 or entry[11]&0x08:continue
        assert not entry[11]&0x10, 'Unexpected subdirectory; extend extractor before proceeding'
        name=entry[:8].decode('ascii').rstrip()
        ext=entry[8:11].decode('ascii').rstrip()
        name+=('.'+ext if ext else '')
        assert name and name not in ('.','..') and '/' not in name and '\\' not in name
        target=(DESTINATION/name).resolve()
        assert target.parent==DESTINATION.resolve()
        cluster=struct.unpack_from('<H',entry,26)[0]
        size=struct.unpack_from('<I',entry,28)[0]
        chunks=[];seen=set();chain=[]
        while 2<=cluster<0xFF8:
            assert cluster<=max_cluster and cluster not in seen
            seen.add(cluster);chain.append(cluster)
            start=data+(cluster-2)*cluster_bytes
            chunks.append(image[start:start+cluster_bytes])
            packed=int.from_bytes(fat[cluster*3//2:cluster*3//2+2],'little')
            cluster=(packed>>4) if cluster&1 else (packed&0xFFF)
        assert not size or cluster>=0xFF8, 'Invalid chain terminator'
        raw=b''.join(chunks)
        assert len(raw)>=size
        raw=raw[:size]
        if target.exists():assert target.read_bytes()==raw, 'Existing output differs: '+name
        files.append((target,raw,entry,dict(name=name,size=size,sha256=sha(raw),
                                          directory_entry_offset=offset,clusters=chain)))
    assert len(files)==69
    DESTINATION.mkdir(exist_ok=True)
    for target,raw,entry,record in files:
        if not target.exists():
            with target.open('xb') as stream:stream.write(raw)
        time_word,date_word=struct.unpack_from('<HH',entry,22)
        try:
            timestamp=datetime(1980+(date_word>>9),(date_word>>5)&15,date_word&31,
                               time_word>>11,(time_word>>5)&63,(time_word&31)*2).timestamp()
            os.utime(target,(timestamp,timestamp))
        except ValueError:
            pass
        assert target.read_bytes()==raw
    assert sha(SOURCE.read_bytes())==sha(image)
    report=dict(source=str(SOURCE.relative_to(ROOT)),source_sha256=sha(image),
                destination=str(DESTINATION.relative_to(ROOT)),file_count=len(files),
                total_bytes=sum(len(raw) for _,raw,_,_ in files),fat_copies_identical=True,
                source_unchanged=True,files=[r for *_,r in files])
    with (ROOT/'reverse/yuuwaku/omake_extraction.json').open('w',encoding='utf-8',newline='\r\n') as stream:
        stream.write(json.dumps(report,indent=2)+'\n')
    print('Extracted',len(files),'files;',report['total_bytes'],'bytes;',
          sum(p.suffix.upper()=='.DA1' for p,_,_,_ in files),'DA1 images')
    print('Verified all file bytes and source image SHA256 unchanged')


if __name__=='__main__':main()
