import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from ..build_opening_patch import append_displays, encode_text, input_pair, ROOT
from ..parse_control_flow import word


class OpeningPatchTests(unittest.TestCase):
    def test_tilde_uses_mapped_wave_not_ascii_overline(self):
        self.assertEqual(encode_text('A~\\n',{'~':'8160'}),bytes.fromhex('4181605c6e'))

    def test_two_byte_table_and_ascii_controls(self):
        self.assertEqual(encode_text(chr(0xAC00) + '\\f', {chr(0xAC00): '889F'}),
                         bytes.fromhex('889f5c66'))

    def test_explicit_space_and_latin_policies(self):
        self.assertEqual(encode_text(chr(0x3000) + chr(0xFF36), {}), bytes.fromhex('814056'))

    def test_unsupported_character_rejected(self):
        with self.assertRaises(ValueError):
            encode_text(chr(0xAC01), {})

    def test_split_chain_uses_appended_offsets_and_original_return(self):
        output = bytearray(b'original')
        start, records = append_displays(output, [b'A\\n', b'B\\f'], 3)
        self.assertEqual(start, 8)
        self.assertEqual(output[:8], b'original')
        self.assertEqual(word(output, start + 1), records[1]['offset'])
        self.assertEqual(word(output, records[1]['offset'] + 1), 3)
        self.assertEqual(output[-1], 0)

    def test_embedded_nul_rejected(self):
        with self.assertRaises(ValueError):
            append_displays(bytearray(), [b'A\0B'], 0)

    def test_input_extension_preserves_existing_user_translation(self):
        temporary_root=(ROOT/'.tmp').resolve()
        temporary_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
            root=Path(directory)
            self.assertTrue(root.resolve().is_relative_to(temporary_root))
            folder=root/'script-pc98/YUWAKU'
            folder.mkdir(parents=True)
            (folder/'T_jpn.json').write_text(json.dumps({'00001=00001':'A'}),encoding='utf-8')
            (folder/'T_kor.json').write_text(json.dumps({'00001=00001':'user edit'}),encoding='utf-8')
            rows=[dict(active=True,original_start=1,original_end_exclusive=2,japanese='A',korean_segments=[dict(text='reference')]),
                  dict(active=True,original_start=3,original_end_exclusive=4,japanese='B',korean_segments=[dict(text='new')])]
            with patch('gspecific.yuwaku.build_opening_patch.ROOT',root):
                result=input_pair('T',dict(records=rows))
            self.assertEqual(result,{'00001=00001':'user edit','00003=00003':'new'})


if __name__ == '__main__':
    unittest.main()
