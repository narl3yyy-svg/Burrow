import base64
import unittest

from burrow import keys


class KeyTests(unittest.TestCase):
    # RFC 7748 section 6.1 (Alice's key pair).
    ALICE_PRIV = "77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"
    ALICE_PUB = "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"

    def b64(self, hexstr):
        return base64.b64encode(bytes.fromhex(hexstr)).decode()

    def test_rfc7748_vector(self):
        self.assertEqual(keys.public_key(self.b64(self.ALICE_PRIV)), self.b64(self.ALICE_PUB))

    def test_pure_python_fallback_matches(self):
        raw = bytes.fromhex(self.ALICE_PRIV)
        self.assertEqual(keys._x25519_pure(raw, keys._BASEPOINT).hex(), self.ALICE_PUB)
        for _ in range(5):
            priv = keys.generate_private_key()
            pure = base64.b64encode(keys._x25519_pure(keys.decode_key(priv), keys._BASEPOINT)).decode()
            self.assertEqual(pure, keys.public_key(priv))

    def test_generated_keys_are_clamped_and_valid(self):
        for _ in range(20):
            raw = keys.decode_key(keys.generate_private_key())
            self.assertEqual(len(raw), 32)
            self.assertEqual(raw[0] & 7, 0)
            self.assertEqual(raw[31] & 0xC0, 0x40)

    def test_invalid_keys(self):
        for bad in ["", "abc", "A" * 44, "!" * 43 + "=", base64.b64encode(b"x" * 31).decode()]:
            self.assertFalse(keys.is_valid_key(bad), bad)
            self.assertIsNone(keys.public_key(bad))


if __name__ == "__main__":
    unittest.main()
