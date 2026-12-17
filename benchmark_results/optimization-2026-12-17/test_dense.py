"""Round trips cover transport syntax, malformed inputs and the public compiler."""

import ast
import importlib.util
import random
import unittest

import dense_packing as d


class DenseTests(unittest.TestCase):
    def test_near_far_and_self_overlap(self):
        self.assertEqual(d.unpack_dense("`:a,b;@063"), "a,b;a,b;")
        self.assertEqual(d.unpack_dense("`:a,b;$004007"), "a,b;a,b;a,b")
        self.assertEqual(d.unpack_dense("`:!@019"), "!" * 21)

    def test_patch(self):
        self.assertEqual(d.unpack_dense("`:a(b);~050402c"), "a(b);a(c)")
        raw = 'build(a,b){writer.write(a,format="json",indent=2);writer.write(b,format="json",indent=2)'
        text = d.pack_dense(raw, shared=False)
        self.assertIn("~", text)
        self.assertEqual(d.unpack_dense(text), raw)
        for before, after in zip(d.counts(raw), d.counts(text)):
            self.assertLess(after, before)

    def test_dictionary(self):
        self.assertEqual(len(d.phrases()), 512)
        for glyph, value in d.phrases().items():
            self.assertEqual(d.counts(glyph), (1, 1))
            # The dictionary layer may contain a prefix of a copy marker.
            # Complete the escape sequence before decoding the next layer.
            tail = value[-1] if value[-1] in d.MARKS else ""
            self.assertEqual(d.unpack_dense("`)" + glyph + tail), value)
        raw = "f(values){if values:>values[0];else:>None"
        msg = d.pack_dense(raw)
        self.assertIn(msg[:2], d.PLAIN)
        self.assertEqual(d.unpack_dense(msg), raw)
        raw += ";> '一'"
        self.assertFalse(any(k.startswith("shared") for k, _ in d.candidates(raw)))
        self.assertEqual(d.unpack_dense(d.pack_dense(raw)), raw)

    def test_alias_modes_and_collisions(self):
        self.assertEqual(d.unpack_dense("`.long_value+A"), "long_value+long_value")
        self.assertEqual(d.unpack_dense("`,a.bcd+A"), "a.bcd+a.bcd")
        self.assertEqual(d.unpack_dense("`;long+long_name+A"), "long+long_name+long_name")
        self.assertIsNone(d._names("long_value+A", d.WORD, 4))
        self.assertIsNone(d._names("alpha.beta+A", d.PATH, 4))

    def test_reserved_characters(self):
        self.assertEqual(d.unpack_dense("`:@@$$~~"), "@$~")
        self.assertEqual(d.unpack_dense(""), "")
        with self.assertRaises(ValueError):
            d.pack_dense("`:already packed")

    def test_invalid_and_bounded(self):
        for body in ("@", "$003", "~010502", "~010502x", "$000001",
                     "x$001000", "x@999", "@０１２", "x~010501"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                d.unpack_dense("`:" + body)
        for text in ("`:!@019", "`.abcdefghij+A", "`)一一一一一一一"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                d.unpack_dense(text, max_chars=15)

    def test_many_inputs(self):
        rng = random.Random(1117)
        pool = ["abc", "a.b", "café", "調", "α", "☀", "A", "B", "foo_bar",
                "000", "@", "~", "$", "`", "'", " ", "\r\n", "(", ")", ";", "if "]
        for _ in range(250):
            segment = "".join(rng.choices(pool, k=rng.randrange(1, 22)))
            raw = "f(x){" + segment + ";x;" + segment + ";y;" + segment
            for name, text in d.candidates(raw):
                self.assertEqual(d.unpack_dense(text), raw, name)
            best = d.pack_dense(raw)
            self.assertEqual(d.unpack_dense(best), raw)
            self.assertTrue(all(a <= b for a, b in zip(d.counts(best), d.counts(raw))))

    @unittest.skipUnless(importlib.util.find_spec("kern_packing"), "requires public Dec 11 checkout")
    def test_public_compiler(self):
        from kern_transpiler import transpile
        from kern_compiler import compile_kern
        source = "def fetch(long_value):\n    return max(long_value, long_value)\n"
        raw = transpile(source)
        old = transpile(source, packed=True)
        self.assertEqual(d.unpack_dense(old), raw)
        for shared in (False, True):
            text = d.pack_dense(raw, shared=shared)
            restored = d.unpack_dense(text)
            self.assertEqual(raw, restored)
            rebuilt = ast.parse(compile_kern(restored))
            self.assertEqual(ast.dump(ast.parse(source)), ast.dump(rebuilt))
            self.assertTrue(all(x <= y for x, y in zip(d.counts(text), d.counts(old))))


if __name__ == "__main__":
    unittest.main()
