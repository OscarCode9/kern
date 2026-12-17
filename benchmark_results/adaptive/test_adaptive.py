"""Tests for the experimental transport, with no corpus or external weights."""

import ast
import subprocess
import sys
import unittest
from unittest.mock import patch

import adaptive
import phrase_codec
from adaptive import HERE, NATIVE, ROOT, Encoding, choose, options, unpack, validated
from minimum import MinimumBPE


SOURCE = """\
def pairs(records, suffix):
    result = []
    for record in records:
        result.append((record, record + suffix))
    return result
"""


class AdaptiveTests(unittest.TestCase):
    def test_cost_and_exact_kern(self):
        raw = validated(SOURCE, False)
        candidates = list(options(raw, shared=True, table_size=phrase_codec.FULL))
        self.assertIn(("plain", raw), candidates)
        self.assertTrue(any(name.startswith("table_") for name, _ in candidates))
        for _, msg in candidates:
            self.assertEqual(unpack(msg), raw)
        for name in ("cl100k_base", "o200k_base", "kern-16k"):
            enc = Encoding(name)
            cost, label, msg = choose(SOURCE, enc, shared=True, table_size=phrase_codec.FULL)
            self.assertTrue(label.startswith("standard/"))
            self.assertEqual(cost, min(enc.count(t) for _, t in candidates))
            self.assertEqual(unpack(msg), raw)

    def test_opt_in_compact(self):
        enc = Encoding("o200k_base")
        cost, label, msg = choose(SOURCE, enc, compact=True)
        self.assertLessEqual(cost, choose(SOURCE, enc)[0])
        self.assertEqual(unpack(msg), validated(SOURCE, label.startswith("compact/")))
        ns = {}
        exec(adaptive.compile_kern(unpack(msg)), ns)
        self.assertEqual(ns["pairs"](["a", "ñ"], "!"), [("a", "a!"), ("ñ", "ñ!")])

    def test_invalid_compact_falls_back(self):
        original = adaptive.transpile

        def broken(source, compact):
            if compact:
                return "x=0"
            return original(source)

        with patch.object(adaptive, "transpile", side_effect=broken):
            _, label, msg = choose(SOURCE, Encoding("cl100k_base"), compact=True)
        self.assertTrue(label.startswith("standard/"))
        self.assertEqual(unpack(msg), validated(SOURCE, False))

    def test_reject_mismatched_source_and_lossy_tokenizer(self):
        enc = Encoding("o200k_base")
        with patch.object(adaptive, "transpile", return_value="x=0"):
            with self.assertRaisesRegex(ValueError, "normalized AST"):
                choose(SOURCE, enc)
        enc.decode = lambda ids: ""
        with self.assertRaisesRegex(ValueError, "every proposed"):
            choose(SOURCE, enc, compact=True, shared=True, table_size=phrase_codec.FULL)

    def test_phrase_collision_and_limits(self):
        glyph, phrase = next(iter(phrase_codec.vocabulary().items()))
        self.assertIsNone(phrase_codec.encode(glyph + phrase))
        msg = phrase_codec.PREFIX + glyph * 8
        self.assertEqual(phrase_codec.expand(msg, 128), phrase * 8)
        with self.assertRaisesRegex(ValueError, "Expanded"):
            phrase_codec.expand(msg, len(msg))
        with self.assertRaisesRegex(ValueError, "Encoded"):
            phrase_codec.expand(msg, 3)

    def test_unicode_and_markers(self):
        text = "first(n){>[x*x for x in range(n)]\n'🙂á✓@$$~~`<|endoftext|>'"
        for _, msg in options(text, shared=True, table_size=phrase_codec.FULL):
            self.assertEqual(unpack(msg), text)
            self.assertGreater(Encoding("o200k_base").count(msg), 0)
        self.assertIsNotNone(phrase_codec.encode(text))

    def test_cli_decoder_needs_only_python(self):
        source = (ROOT / "examples/empleados/api.py").read_bytes()
        cli = str(HERE / "adaptive.py")
        message = subprocess.run([sys.executable, cli, "--table-size", str(phrase_codec.FULL)],
                                 input=source, capture_output=True, check=True)
        self.assertTrue(message.stdout.startswith(phrase_codec.PREFIX.encode()))
        decoded = subprocess.check_output([sys.executable, "-S", cli, "--decode"], input=message.stdout)
        self.assertEqual(ast.dump(ast.parse(decoded)), ast.dump(ast.parse(source)))

    def test_native_minimum(self):
        minimum = MinimumBPE(NATIVE)
        enc = Encoding("kern-16k")
        for text in ("", "a", "✨ café 中文", SOURCE, validated(SOURCE, True)):
            ids = minimum.encode(text)
            self.assertLessEqual(len(ids), enc.count(text))
            self.assertEqual(enc.decode(ids), text)
            self.assertEqual(minimum.decode(ids), text)
        # The published vocabulary admits a shorter segmentation than
        # ordinary BPE for this string. Enumerate all ASCII cuts independently.
        text = "x=hello_world"
        vocab = minimum.vocabulary.get_vocab()
        costs = [0]
        for end in range(1, len(text) + 1):
            costs.append(1 + min(costs[i] for i in range(end) if text[i:end] in vocab))
        self.assertEqual(minimum.count(text), costs[-1])
        self.assertLess(costs[-1], enc.count(text))
        for invalid in ([True], [-1], [1000000], 1, ["2"]):
            with self.assertRaises(ValueError):
                minimum.decode(invalid)

    def test_dictionary_prefixes(self):
        raw = validated(SOURCE, False)
        for n in phrase_codec.SIZES:
            allowed = set(list(phrase_codec.vocabulary())[:n])
            encoded = phrase_codec.encode(raw, n)
            if encoded:
                self.assertEqual(unpack(encoded), raw)
                used = set(encoded) & set(phrase_codec.vocabulary())
                self.assertTrue(used <= allowed)
            if n == 0:
                self.assertIsNone(encoded)

    def test_native_id_cli(self):
        cli = [sys.executable, str(HERE / "adaptive.py"), "--native-ids", "--tokenizer", "kern-16k"]
        encoded = subprocess.run(cli, input=SOURCE.encode(), capture_output=True, check=True)
        decoded = subprocess.check_output(cli + ["--decode"], input=encoded.stdout)
        self.assertEqual(ast.dump(ast.parse(decoded)), ast.dump(ast.parse(SOURCE)))


if __name__ == "__main__":
    unittest.main()
