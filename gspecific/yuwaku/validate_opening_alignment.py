"""Reload alignment artifacts and verify source slices and complete coverage."""
import json
from pathlib import Path

from .align_openings import BASE, NAMES, ROOT, decode_korean
from .parse_control_flow import save


def main():
    displays = labels = active = segments = 0
    for name in NAMES:
        jp = (ROOT / 'fmtown-extracted/jpn' / name).read_bytes()
        ko = (ROOT / 'fmtown-extracted/kor' / name).read_bytes()
        report = json.loads((BASE / 'opening_alignment' / (name + '.json')).read_text(encoding='utf-8'))
        assert not report['conflicts']
        assert not report['summary']['extra_korean_display_commands']
        owned = set()
        for row in report['records']:
            raw = jp[row['original_start']:row['original_end_exclusive']]
            assert raw == bytes.fromhex(row['japanese_raw_hex'])
            assert raw.decode('cp932') == row['japanese']
            text = []
            for segment in row['korean_segments']:
                raw = ko[segment['start']:segment['end_exclusive']]
                assert raw == bytes.fromhex(segment['raw_hex'])
                assert decode_korean(raw) == segment['text']
                text.append(segment['text'])
                if row['kind'] == 'display':
                    assert segment['command'] not in owned
                    owned.add(segment['command'])
                    segments += 1
            assert ''.join(text) == row['korean']
            if row['kind'] == 'display':
                displays += 1
            else:
                labels += 1
                active += row['active']
        for language, source in [('jpn', jp), ('kor', ko)]:
            flow = json.loads((BASE / 'fmtown_opening_flow' / language / (name + '.json')).read_text(encoding='utf-8'))
            restored = bytearray()
            for chunk in flow['chunks']:
                assert chunk['start'] == len(restored)
                restored.extend(bytes.fromhex(chunk['raw_hex']))
            assert bytes(restored) == source
            assert not flow['stops'] and not flow['conflicts']
    result = dict(original_display_records=displays, korean_display_segments=segments,
                  choice_label_slots=labels, active_choice_labels=active,
                  verified_source_pairs=displays + labels, byte_reconstructions=6,
                  duplicated_display_segment_owners=0, unmapped_korean_display_segments=0)
    save(BASE / 'opening_alignment/validation.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
