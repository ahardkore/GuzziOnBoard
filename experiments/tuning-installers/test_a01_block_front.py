"""Source-writer requests vs actual target prefix; no scripted ECU success."""
import unittest
from a01_block_front import replay_block_front
from a01_target_replay import load_functions
from honda_writer_audit import inputs, load_selected, replay


def packet(current, following, value=0):
    body = current.to_bytes(2, 'big') + bytes([value])*128 + following.to_bytes(2, 'big')
    inner = (-sum(body) & 65535).to_bytes(2, 'big')
    frame = bytes([0x7e, 139, 1, 6]) + body + inner
    return frame + bytes([-sum(frame) & 255])


class BlockFrontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.functions = load_functions()

    def run_prefix(self, frame, expected=0x600, started=1, mode=1):
        return replay_block_front(frame, expected=expected, started=started,
                                  mode=mode, functions=self.functions)

    def test_all_source_writer_frames(self):
        source, image = inputs()
        _, link = replay(load_selected(source), image)
        blocks = [p for _, p in link.commands if p[:2] == [1, 6]]
        self.assertEqual(len(blocks), 2048)
        for index, payload in enumerate(blocks):
            raw = bytes([0x7e, 139] + payload)
            frame = raw + bytes([-sum(raw) & 255])
            result = self.run_prefix(frame, expected=index*8)
            self.assertEqual(result['path'], 'decrypt', index)
            self.assertEqual(result['current'], index*8)
            self.assertEqual(result['next'], (index+1)*8 if index < 2047 else 0)

    def test_initial_skip_mode_and_start_transition(self):
        for current in (0, 8, 0x5f8):
            self.assertEqual(self.run_prefix(packet(current, current+8), started=0)['path'], 'skip')
        result = self.run_prefix(packet(0x600, 0x608), started=0)
        self.assertEqual(result['path'], 'decrypt')
        self.assertEqual(result['ram'][0x22a], 1)
        self.assertEqual(self.run_prefix(packet(0, 8), expected=0, started=0, mode=0)['path'], 'decrypt')

    def test_checksum_corruption_every_inner_position(self):
        frame = packet(0x600, 0x608)
        for position in range(4, 138):
            corrupt = bytearray(frame)
            corrupt[position] ^= 1
            self.assertEqual(self.run_prefix(bytes(corrupt))['path'], 'reject', position)

    def test_address_checks_and_terminal_special_case(self):
        for current, following in ((0x601, 0x610), (0x600, 0x607), (0x600, 0x600),
                                   (0x600, 0x4008), (0x608, 0x610), (0x608, 0)):
            self.assertEqual(self.run_prefix(packet(current, following))['path'], 'reject')
        self.assertEqual(self.run_prefix(packet(0x600, 0))['path'], 'decrypt')
        self.assertEqual(self.run_prefix(packet(0x600, 0x4000))['path'], 'decrypt')
        # Terminal branch checks equality, not the nonterminal alignment gates.
        self.assertEqual(self.run_prefix(packet(0x601, 0), expected=0x601)['path'], 'decrypt')

    def test_reject_bad_inputs(self):
        for request in (b'', bytearray(packet(0x600, 0x608))):
            with self.assertRaises(ValueError):
                self.run_prefix(request)
        with self.assertRaises(ValueError):
            self.run_prefix(packet(0x600, 0x608), expected=-1)


if __name__ == '__main__':
    unittest.main()
