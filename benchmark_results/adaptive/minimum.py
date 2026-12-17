"""Exact minimum number of byte-BPE vocabulary IDs for a fixed UTF-8 string.

This is a different encoder, for research with native models accepting IDs.
An API accepting only text will tokenize the text again.
"""

import json
from pathlib import Path

from tokenizers import Tokenizer


def byte_alphabet():
    # Hugging Face ByteLevel maps printable non-space bytes to Latin-1.
    # Its remaining symbols start at U+0100 in byte order.
    extra = iter(map(chr, range(256, 512)))
    return tuple(chr(b) if 33 <= b <= 126 or 161 <= b <= 172 or 174 <= b <= 255
                 else next(extra) for b in range(256))


class MinimumBPE:
    def __init__(self, path):
        config = json.loads(Path(path).read_bytes())
        if (config["model"]["type"] != "BPE" or config.get("normalizer")
                or (config.get("decoder") or {}).get("type") != "ByteLevel"):
            raise ValueError("Expected a native byte-level BPE")
        self.vocabulary = Tokenizer.from_file(str(path))
        self.alphabet = byte_alphabet()
        self.root = {}
        special = {row["id"] for row in config["added_tokens"]}
        self.allowed = set(config["model"]["vocab"].values()) - special
        for text, idx in config["model"]["vocab"].items():
            if idx in special:
                continue
            node = self.root
            for char in text:
                node = node.setdefault(char, {})
            node[None] = idx
        if any(char not in self.root or None not in self.root[char] for char in self.alphabet):
            raise ValueError("Missing byte fallback")

    def encode(self, text):
        symbols = [self.alphabet[b] for b in text.encode("utf-8")]
        size = len(symbols)
        cost = [size + 1] * size + [0]
        step = [None] * size
        for start in reversed(range(size)):
            node = self.root
            end = start
            while end < size and (node := node.get(symbols[end])):
                end += 1
                if None in node and 1 + cost[end] < cost[start]:
                    cost[start] = 1 + cost[end]
                    step[start] = (node[None], end)
        ids = []
        index = 0
        while index < size:
            token, index = step[index]
            ids.append(token)
        if self.vocabulary.decode(ids, skip_special_tokens=False) != text:
            raise ValueError("Native segmentation lost text")
        return ids

    def count(self, text):
        return len(self.encode(text))

    def decode(self, ids):
        if not isinstance(ids, list) or any(type(i) is not int or i not in self.allowed for i in ids):
            raise ValueError("Expected a list of native vocabulary IDs")
        text = self.vocabulary.decode(ids, skip_special_tokens=False)
        if self.encode(text) != ids:
            raise ValueError("Expected a canonical minimum-ID message")
        return text
