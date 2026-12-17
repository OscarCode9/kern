"""Select shared phrases by greedy coverage of joint BPE token intervals."""

import argparse
import builtins
import heapq
import json
import keyword
import re
from collections import Counter, defaultdict
from itertools import accumulate
from pathlib import Path

from dense_packing import _encodings, counts


TERMS = set(keyword.kwlist) | set(dir(builtins)) | set("""
    exc imp cls args kwargs key keys value values name result data item items
    get setdefault copy pop add remove append extend insert update index count
    lower upper strip startswith endswith replace split format join read write
    os path sys np array shape dtype zeros utf error log logger logging warning
    info debug message msg params help argument url file line options default
    attr attrname config node field fields object status error response request
""".split())


def windows(text):
    """Look only at complete tokens in both encodings, never inside UTF-8."""
    data = text.encode()
    offsets = []
    for enc in _encodings():
        tokens = enc.decode_tokens_bytes(enc.encode_ordinary(text))
        offsets.append(set(accumulate(map(len, tokens))))
    ends = [0] + sorted(offsets[0] & offsets[1])
    for i, start in enumerate(ends[:-1]):
        for end in ends[i + 1:i + 6]:
            if end - start > 24:
                break
            part = data[start:end]
            if len(part) >= 2 and part.isascii() and not part.isalnum():
                yield part, start, end


def train(raw, size):
    # Count distinct documents first to avoid learning individual long samples.
    frequency = Counter()
    for text in raw:
        frequency.update({phrase for phrase, _, _ in windows(text)})
    weight = {}
    for phrase, docs in frequency.items():
        words = re.findall(r"[a-zA-Z]{2,}", phrase.decode())
        if docs >= 50 and TERMS.issuperset(words):
            gain = sum(counts(phrase.decode())) - 2
            if gain > 0:
                weight[phrase] = gain
    places = defaultdict(list)
    used = bytearray(sum(len(text.encode()) for text in raw))
    offset = 0
    for text in raw:
        for phrase, start, _ in windows(text):
            if phrase in weight:
                places[phrase].append(offset + start)
        offset += len(text.encode())
    heap = [(-weight[phrase] * len(sites), phrase) for phrase, sites in places.items()]
    heapq.heapify(heap)
    table = {}
    glyphs = (chr(i) for i in range(0x4E00, 0xA000) if counts(chr(i)) == (1, 1))
    while heap and len(table) < size:
        priority, phrase = heapq.heappop(heap)
        free = []
        end = 0
        for start in places[phrase]:
            stop = start + len(phrase)
            if start >= end and not any(used[start:stop]):
                free.append(start)
                end = stop
        if not free:
            continue
        # Scores only decrease. Update a stale bound before accepting its key.
        actual = -weight[phrase] * len(free)
        if priority != actual:
            heapq.heappush(heap, (actual, phrase))
            continue
        table[next(glyphs)] = phrase.decode()
        for start in free:
            used[start:start + len(phrase)] = b"\x01" * len(phrase)
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with (args.cache / "train.jsonl").open() as rows:
        raw = [json.loads(row)[1] for row in rows]
    table = train(raw, 512)
    args.output.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
