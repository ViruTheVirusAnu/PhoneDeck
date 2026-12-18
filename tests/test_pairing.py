import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from phonedeck import cli, pairing


class PairingPayloadTests(unittest.TestCase):
    def test_uri_shape_and_encoding(self):
        self.assertEqual(
            pairing.pairing_uri("192.168.0.108", 8765, "012345"),
            "phonedeck://pair?v=1&host=192.168.0.108&port=8765&code=012345")
        self.assertEqual(
            pairing.pairing_uri("2001:db8::1", 8765, "012345"),
            "phonedeck://pair?v=1&host=2001%3Adb8%3A%3A1&port=8765&code=012345")

    def test_invalid_fields_raise(self):
        for host, port, code in (("", 8765, "123456"), ("bad host", 8765, "123456"),
                                 ("192.168.1.2\n", 8765, "123456"), ("laptop\n", 8765, "123456"),
                                 ("laptop", 0, "123456"), ("laptop", 70000, "123456"),
                                 ("laptop", 8765, "12345"), ("laptop", 8765, "123456\n"),
                                 ("laptop", 8765, "12a456")):
            with self.assertRaises(ValueError):
                pairing.pairing_uri(host, port, code)


class PairCliTests(unittest.TestCase):
    def test_pair_prints_qr_and_keeps_code_and_address_text(self):
        with mock.patch.object(cli, "_call", return_value={"code": "012345", "expires_in": 300}), \
             mock.patch.object(cli, "lan_ip", return_value="192.168.0.108"), \
             mock.patch.object(cli, "_port", return_value=8765), \
             mock.patch.object(cli.qr, "render_terminal", return_value="<QR>") as render, \
             mock.patch.object(sys, "argv", ["phonedeck", "pair"]), \
             redirect_stdout(io.StringIO()) as out:
            cli.main()
        uri = "phonedeck://pair?v=1&host=192.168.0.108&port=8765&code=012345"
        render.assert_called_once_with(uri)
        text = out.getvalue()
        self.assertIn("<QR>", text)
        self.assertIn("012345", text)
        self.assertIn("http://192.168.0.108:8765", text)


if __name__ == "__main__":
    unittest.main()
