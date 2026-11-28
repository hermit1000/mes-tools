import unittest
from ..parse_control_flow import analyze


class ControlFlowTests(unittest.TestCase):
    def test_unknown_opcode_stops(self):
        r = analyze(bytes([0x53, 1]), {})
        self.assertEqual([n['offset'] for n in r['nodes']], [0])
        self.assertEqual(r['stops'][0]['reason'], 'unsupported opcode')

    def test_conditional_follows_both_edges(self):
        r = analyze(bytes.fromhex('080000000008000101'), {})
        self.assertEqual(r['nodes'][0]['successors'], [7, 8])
        self.assertFalse(r['conflicts'])

    def test_unbounded_index_does_not_guess_targets(self):
        r = analyze(bytes.fromhex('05e803030001'), {})
        self.assertEqual(len(r['nodes']), 1)
        self.assertIn('without proven', r['stops'][0]['reason'])

    def test_call_return_uses_stack(self):
        # call offset 4; return to 3; opcode01 exits.
        r = analyze(bytes.fromhex('3204000133'), {})
        nodes = {n['offset']: n for n in r['nodes']}
        self.assertEqual(nodes[0]['successors'], [4])
        self.assertEqual(nodes[4]['successors'], [3])
        self.assertEqual(nodes[3]['successors'], [])
        self.assertFalse(r['stops'])

    def test_stored_continuation_can_be_backward(self):
        r = analyze(bytes.fromhex('0900004100'), {})
        self.assertEqual(r['nodes'][0]['successors'], [0])
        self.assertEqual(r['data_spans'][0]['end_exclusive'], 5)

    def test_branch_into_operand_reports_overlap(self):
        r = analyze(bytes.fromhex('040100'), {})
        self.assertEqual(r['conflicts'][0]['kind'], 'command overlap')

    def test_truncated_command_stops(self):
        r = analyze(bytes.fromhex('08'), {})
        self.assertIn('truncated', r['stops'][0]['reason'])

    def test_immediate_choice_bounds_index_table(self):
        data = bytes.fromhex('021a0001e803') + bytes(20) + bytes.fromhex('05e803210022000101')
        choice = dict(next_offset=26, variable_address=1000, count=1, labels=[])
        r = analyze(data, {0: choice})
        branch = next(n for n in r['nodes'] if n['offset'] == 26)
        self.assertEqual(branch['successors'], [33, 34])
        self.assertFalse(r['stops'])

    def test_opaque_bytes_survive_storage(self):
        original = bytes.fromhex('01ff008153')
        r = analyze(original, {})
        rebuilt = b''.join(bytes.fromhex(c['raw_hex']) for c in r['chunks'])
        self.assertEqual(rebuilt, original)

    def test_native_call_is_not_traversed(self):
        r = analyze(bytes.fromhex('00030001'), {})
        self.assertEqual(len(r['nodes']), 1)
        self.assertEqual(r['stops'][0]['reason'], 'native script code call')

    def test_reviewed_palette_native_returns_to_next_command(self):
        for stub in ('b8001ecd40cb', 'b8011ecd40cb'):
            r = analyze(bytes.fromhex('00040001' + stub), {})
            self.assertFalse(r['stops'])
            self.assertEqual(r['nodes'][0]['successors'], [3])
            self.assertEqual(r['nodes'][0]['native']['target'], 4)
            self.assertFalse(r['conflicts'])

    def test_other_palette_argument_is_not_assumed_safe(self):
        r = analyze(bytes.fromhex('00040001b8021ecd40cb'), {})
        self.assertEqual(r['stops'][0]['reason'], 'native script code call')

    def test_script_transfer_has_no_local_fallthrough(self):
        r = analyze(b'\x16N_NEXT.BIN\0\x01', {})
        self.assertFalse(r['stops'])
        self.assertEqual(len(r['nodes']), 1)
        self.assertEqual(r['nodes'][0]['successors'], [])
        transfer = r['nodes'][0]['script_transfer']
        self.assertEqual(transfer['filename'], 'N_NEXT.BIN')
        self.assertTrue(transfer['resets_return_stack'])

    def test_unterminated_transfer_stops(self):
        r = analyze(b'\x16N_NEXT.BIN', {})
        self.assertEqual(r['stops'][0]['reason'], 'unterminated script filename')


if __name__ == '__main__':
    unittest.main()
