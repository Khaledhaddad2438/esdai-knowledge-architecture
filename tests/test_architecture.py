import hashlib
import unicodedata
import unittest


def normalize_name(name: str) -> str:
    return unicodedata.normalize(
        "NFKC", name
    ).strip().casefold()


def make_fingerprint(name: str) -> str:
    normalized = normalize_name(name)
    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()[:16]


class TestESDAIFingerprint(unittest.TestCase):

    def test_same_name_same_fingerprint(self):
        self.assertEqual(
            make_fingerprint("Combustion"),
            make_fingerprint("Combustion")
        )

    def test_case_insensitive_identity(self):
        self.assertEqual(
            make_fingerprint("Combustion"),
            make_fingerprint("COMBUSTION")
        )

    def test_whitespace_normalization(self):
        self.assertEqual(
            make_fingerprint(" Combustion "),
            make_fingerprint("Combustion")
        )

    def test_unicode_normalization(self):
        self.assertEqual(
            normalize_name("ＡＢＣ"),
            normalize_name("ABC")
        )

    def test_fingerprint_length(self):
        self.assertEqual(
            len(make_fingerprint("Oxygen")),
            16
        )

    def test_different_names(self):
        self.assertNotEqual(
            make_fingerprint("Oxygen"),
            make_fingerprint("Heat")
        )


if __name__ == "__main__":
    unittest.main()