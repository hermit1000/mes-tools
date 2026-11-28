"""Collect decoded PNGs and omit FM Korean images identical to Japanese."""
import hashlib
import json
from pathlib import Path

from PIL import Image

from .paths import ROOT
from .paths import BASE


def save(path, value):
    with path.open('w', encoding='utf-8', newline='\r\n') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def equal_images(left, right):
    with Image.open(left) as a, Image.open(right) as b:
        return a.size == b.size and a.convert('RGB').tobytes() == b.convert('RGB').tobytes()


def main():
    report_path = BASE / 'image_decode_report.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    entries = {(r['version'], Path(r['source']).name): r for r in report['results']}
    plans = []
    for record in report['results']:
        name = Path(record['source']).name
        version = record['version']
        if record.get('png_status') == 'omitted identical to Japanese':
            continue
        source = (ROOT / record['png']).resolve()
        image_root = (ROOT / ('image-pc98' if version == 'pc98-jpn' else 'image-fmtown')).resolve()
        assert source.is_relative_to(image_root) and source.suffix.lower() == '.png'
        language = 'kor' if version == 'fmtown-kor' else 'jpn'
        directory = image_root / 'png'
        if version != 'pc98-jpn':
            directory /= language
        target = directory / (Path(name).stem + '.' + language + '.png')
        remove = False
        if version == 'fmtown-kor':
            japanese = entries[('fmtown-jpn', name)]
            jp_source = ROOT / japanese['png']
            remove = equal_images(source, jp_source)
        if not remove and source != target and target.exists():
            assert source.read_bytes() == target.read_bytes(), str(target)
        plans.append((record, source, target, remove))
    moved = removed = 0
    for record, source, target, remove in plans:
        if remove:
            record['omitted_png_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            source.unlink()
            record['png'] = None
            record['png_status'] = 'omitted identical to Japanese'
            removed += 1
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if source != target:
                if target.exists():
                    source.unlink()  # Identical target was checked during preflight.
                else:
                    source.replace(target)
                moved += 1
            record['png'] = str(target.relative_to(ROOT))
            record['png_status'] = 'present'
    # Japanese paths have now been updated, so alias omitted Korean records.
    for record in report['results']:
        if record.get('png_status') == 'omitted identical to Japanese':
            name = Path(record['source']).name
            record['same_as_png'] = entries[('fmtown-jpn', name)]['png']
        image_root = ROOT / ('image-pc98' if record['version'] == 'pc98-jpn' else 'image-fmtown')
        name = Path(record['source']).name
        meta = image_root / name / (Path(name).stem + '.meta.json')
        value = json.loads(meta.read_text(encoding='utf-8'))
        language = 'kor' if record['version'] == 'fmtown-kor' else 'jpn'
        value['versions'][language] = record
        save(meta, value)
    report['png_layout'] = dict(pc98_jpn='image-pc98/png', fmtown_jpn='image-fmtown/png/jpn',
                               fmtown_kor_changed='image-fmtown/png/kor')
    report['palette_warnings'] = [r.get('png') or r['same_as_png'] for r in report['results']
                                  if r['palette_source'] != 'embedded']
    save(report_path, report)
    counts = {version: sum(r['version'] == version and r.get('png_status') == 'present'
                          for r in report['results']) for version in ('pc98-jpn','fmtown-jpn','fmtown-kor')}
    assert counts == {'pc98-jpn': 155, 'fmtown-jpn': 198, 'fmtown-kor': 5}
    for record in report['results']:
        assert (ROOT / (record.get('png') or record['same_as_png'])).is_file()
    print('Moved', moved, 'PNGs; removed identical FM Korean PNGs:', removed)
    print('PNG counts:', counts)


if __name__ == '__main__':
    main()
