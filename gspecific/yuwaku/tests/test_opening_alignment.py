import unittest

from ..align_openings import HANGUL, decode_korean, display_chain, resolve
from ..parse_control_flow import analyze


class OpeningAlignmentTests(unittest.TestCase):
    def test_complete_hangul_table_decodes(self):
        for raw, character in HANGUL.items():
            self.assertEqual(decode_korean(raw), character)

    def test_mixed_ascii_japanese_and_hangul(self):
        raw = b'A' + bytes.fromhex('8175cfb2b09db4b9') + b'\\f'
        expected = 'A' + chr(0x300C) + ''.join(map(chr, (0xCFE0, 0xB8E8, 0xBBF8))) + '\\f'
        self.assertEqual(decode_korean(raw), expected)

    def test_truncated_japanese_pair_rejected(self):
        with self.assertRaises(ValueError):
            decode_korean(b'\x81')

    def test_jump_redirect_resolves_on_instruction_path(self):
        data = bytes.fromhex('040300090a00415c660001')
        report = analyze(data, {})
        nodes = {n['offset']: n for n in report['nodes']}
        self.assertEqual(resolve(data, nodes, 0, 9), (3, [0, 3], None))

    def test_split_display_chain_returns_to_original_continuation(self):
        data = bytes.fromhex('090700415c6e00090e00425c660001')
        report = analyze(data, {})
        nodes = {n['offset']: n for n in report['nodes']}
        segments, error = display_chain(data, nodes, 0, 14, {0})
        self.assertIsNone(error)
        self.assertEqual([s['command'] for s in segments], [0, 7])

    def test_chain_does_not_consume_another_original_display(self):
        data = bytes.fromhex('090700415c6e00090e00425c660001')
        nodes = {n['offset']: n for n in analyze(data, {})['nodes']}
        segments, error = display_chain(data, nodes, 0, 14, {0, 7})
        self.assertEqual(len(segments), 1)
        self.assertIn('another original', error)

    def test_jump_cycle_is_not_a_translation(self):
        data = bytes.fromhex('040000')
        nodes = {n['offset']: n for n in analyze(data, {})['nodes']}
        self.assertEqual(resolve(data, nodes, 0, 9)[2], 'jump cycle')


if __name__ == '__main__':
    unittest.main()
