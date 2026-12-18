import re
import unittest

from phonedeck import qr


class QrEncoderTests(unittest.TestCase):
    def test_version_boundaries_use_smallest_version(self):
        for size, expected in ((14, 21), (15, 25), (26, 25), (27, 29), (42, 29),
                               (43, 33), (62, 33), (63, 37), (84, 37), (85, 41), (106, 41)):
            matrix = qr.encode("a" * size)
            self.assertEqual(len(matrix), expected)
            self.assertTrue(all(len(row) == expected for row in matrix))
        with self.assertRaises(ValueError):
            qr.encode("a" * 107)

    def test_non_ascii_counts_utf8_bytes(self):
        self.assertEqual(len(qr.encode("é" * 7)), 21)   # 14 bytes fits version 1
        with self.assertRaises(ValueError):
            qr.encode("é" * 54)                         # 108 UTF-8 bytes > 106

    def test_structural_patterns_and_determinism(self):
        m = qr.encode("phonedeck://pair?v=1&host=192.168.0.108&port=8765&code=123456")
        self.assertEqual(m, qr.encode("phonedeck://pair?v=1&host=192.168.0.108&port=8765&code=123456"))
        # Three 7x7 finder patterns: dark outer ring, light ring, dark 3x3 centre.
        n = len(m)
        for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
            self.assertTrue(m[r0][c0] and m[r0 + 6][c0 + 6])
            self.assertTrue(m[r0 + 1][c0 + 1] is False)
            self.assertTrue(all(m[r0 + 3][c0 + i] for i in range(2, 5)))
        # Timing patterns alternate; fixed dark module is dark.
        for i in range(8, n - 8):
            self.assertEqual(m[6][i], i % 2 == 0)
            self.assertEqual(m[i][6], i % 2 == 0)
        version = (n - 17) // 4
        self.assertTrue(m[4 * version + 9][8])

    def test_terminal_render_has_quiet_zone_and_explicit_contrast(self):
        out = qr.render_terminal("hi")
        self.assertIn("\x1b[", out)
        self.assertTrue(out.rstrip().endswith("\x1b[0m"))
        plain = re.sub(r"\x1b\[[0-9;]*m", "", out).rstrip("\n")
        lines = plain.splitlines()
        modules = len(qr.encode("hi")) + 8          # 4-module quiet zone each side
        self.assertEqual(len(lines), (modules + 1) // 2)
        self.assertTrue(all(len(line) == modules for line in lines))
        self.assertIn("▀", plain)
        self.assertIn("48;5;15", out)               # white light-module background
        self.assertIn("38;5;0", out)                # black dark-module foreground


if __name__ == "__main__":
    unittest.main()
