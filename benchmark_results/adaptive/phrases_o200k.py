"""Learn a separate phrase table for o200k from the repository-split training data."""

import argparse
import heapq
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import tiktoken


# Restrict learned words to recurring language and library terms.
from learn import TERMS


def learn(rows, size, minimum):
    enc = tiktoken.get_encoding("o200k_base")
    documents = [enc.encode_ordinary(text) for text in rows]
    tokens = [t for doc in documents for t in doc]

    @lru_cache(maxsize=65536)
    def valid(token):
        raw = enc.decode_single_token_bytes(token)
        return raw.isascii() and all(32 <= c < 127 for c in raw) and TERMS.issuperset(
            re.findall(r"[A-Za-z]{2,}", raw.decode("ascii")))

    # Extend only prefixes found in at least 'minimum' distinct files. Within
    # a document a phrase may occur many times, but it has a single vote.
    prefix = None
    weights = {}
    for n in range(2, 7):
        freq = Counter()
        for doc in documents:
            freq.update({span for span in zip(*(doc[i:] for i in range(n)))
                         if (prefix is None or span[:-1] in prefix) and all(map(valid, span))})
        prefix = {span for span, count in freq.items() if count >= minimum}
        for span in prefix:
            value = enc.decode(span)
            if len(value) <= 32 and not value.isalnum() and TERMS.issuperset(re.findall(r"[A-Za-z]{2,}", value)):
                weights[span] = n - 1

    trie = {}
    for span in weights:
        branch = trie
        for token in span:
            branch = branch.setdefault(token, {})
        branch[None] = span
    places = defaultdict(list)
    offset = 0
    for doc in documents:
        for i in range(len(doc)):
            branch = trie
            j = i
            while j < len(doc) and (branch := branch.get(doc[j])):
                j += 1
                if None in branch:
                    places[branch[None]].append(offset + i)
        offset += len(doc)
    heap = [(-weights[word] * len(sites), word) for word, sites in places.items()]
    heapq.heapify(heap)
    used = bytearray(len(tokens))
    table = {}
    glyphs = iter(chr(i) for i in range(0x4E00, 0xA000)
                  if len(enc.encode_ordinary(chr(i))) == 1)
    while heap and len(table) < size:
        bound, span = heapq.heappop(heap)
        free = []
        end = 0
        for start in places[span]:
            if start >= end and not any(used[start:start + len(span)]):
                free.append(start)
                end = start + len(span)
        score = -weights[span] * len(free)
        if score == 0:
            continue
        if score != bound:
            heapq.heappush(heap, (score, span))
            continue
        table[next(glyphs)] = enc.decode(span)
        for start in free:
            used[start:start + len(span)] = b"\x01" * len(span)
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with (args.cache / "train.jsonl").open() as rows:
        table = learn((json.loads(line) for line in rows), 2304, 12)
    print(len(table), "entries")
    args.output.write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
