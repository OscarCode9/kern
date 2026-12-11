"""Regression cases for the experimental repeat formats."""
import random
import unittest

from repeats import expand, initials, pack_copies, unpack_copies, wrap


class RepeatTests(unittest.TestCase):
    def test_words_shadow_and_rebind(self):
        text = "database database dataset dataset database database"
        encoded = initials(text, "w")
        self.assertEqual(encoded, "database D dataset D database D")
        self.assertEqual(expand(wrap("w", encoded)), text)

    def test_existing_capital(self):
        self.assertIsNone(initials("database D", "w"))
        text = "D database database"
        self.assertEqual(expand(wrap("w", initials(text, "w"))), text)

    def test_paths_and_unicode(self):
        text = "café.variable + 用户.字段 + café.variable + obj.other + obj.other"
        encoded = initials(text, "p")
        self.assertIn(" + V + ", encoded)
        self.assertEqual(expand(wrap("p", encoded)), text)

    def test_copy_offsets_use_decoded_characters(self):
        self.assertEqual(unpack_copies("ñ😀`2:2``4:4`"), "ñ😀" * 4)
        self.assertEqual(unpack_copies("``X`2:2`"), "`X`X")

    def test_invalid_copy(self):
        for body in ["`", "abc`4:1`", "abc`2:3`", "abc`1:0`", "abc`-1:1`"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                unpack_copies(body)

    def test_layers_and_symbol_header(self):
        text = "`a repeated_attribute\nf(obj){long_variable=a;out(long_variable)}"
        text += ";out(\u0027`literal marker — 😁`\u0027)" * 4
        names = wrap("w", initials(text, "w"))
        copies = pack_copies(names, lambda s: (len(s), len(s)))
        self.assertIsNotNone(copies)
        self.assertEqual(expand(wrap("r", copies)), text)

    def test_generated_mixed_text(self):
        rng = random.Random(20261211)
        fragments = ["D", "database", "data_key", "A.B", "用户", "`2:2`", "\n", "..",
                     "many repeated tokens and literal marks `", "'", "_", "ßeta_42"]
        for _ in range(200):
            text = " ".join(rng.choices(fragments, k=40))
            for mode in ("p", "w"):
                body = initials(text, mode)
                if body is not None:
                    self.assertEqual(expand(wrap(mode, body)), text)
            body = pack_copies(text, lambda s: (len(s), len(s)))
            if body is not None:
                self.assertEqual(expand(wrap("r", body)), text)


if __name__ == "__main__":
    unittest.main()
