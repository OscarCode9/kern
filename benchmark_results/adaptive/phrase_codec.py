"""An optional fixed table on top of plain Kern or an existing local message."""

import hashlib
import json
from functools import lru_cache
from itertools import islice
from pathlib import Path


PREFIX = "`\\"
DIGEST = "7b213cba67666f3d1b2f87ec1a3e129cb717483f781e6bfe7f270fcf821db090"
FULL = 2304
SIZES = (0, 64, 128, 256, 512, 1024, FULL)


@lru_cache(maxsize=1)
def vocabulary():
    data = Path(__file__).with_name("phrases.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Incompatible o200k phrase table")
    return json.loads(data)


@lru_cache(maxsize=len(SIZES))
def index(entries):
    import tiktoken
    if entries not in SIZES:
        raise ValueError("Unsupported table size")
    encoding = tiktoken.get_encoding("o200k_base")
    root = {}
    for char, value in islice(vocabulary().items(), entries):
        node = root
        for token in encoding.encode_ordinary(value):
            node = node.setdefault(token, {})
        node[None] = char
    return encoding, root


def encode(message, entries=FULL):
    if not vocabulary().keys().isdisjoint(message):
        return None
    encoding, root = index(entries)
    tokens = encoding.encode_ordinary(message)
    size = len(tokens)
    cost = [0] * (size + 1)
    jumps = {}
    for start in reversed(range(size)):
        cost[start] = 1 + cost[start + 1]
        node = root
        end = start
        while end < size and (node := node.get(tokens[end])):
            end += 1
            if None in node and 1 + cost[end] < cost[start]:
                cost[start] = 1 + cost[end]
                jumps[start] = end, node[None]
    if not jumps:
        return None
    chunks = [PREFIX]
    i = previous = 0
    while i < size:
        if i in jumps:
            # Matched phrases are ASCII, hence cuts are UTF-8 boundaries.
            chunks.append(encoding.decode(tokens[previous:i], errors="strict"))
            i, char = jumps[i]
            chunks.append(char)
            previous = i
        else:
            i += 1
    chunks.append(encoding.decode(tokens[previous:], errors="strict"))
    return "".join(chunks)


@lru_cache(maxsize=1)
def translation():
    return str.maketrans(vocabulary())


def expand(message, limit):
    """Decode once, before the standard local packing layers."""
    if not message.startswith(PREFIX):
        return message
    if len(message) > limit:
        raise ValueError("Encoded input exceeds size limit")
    body = message[len(PREFIX):]
    table = vocabulary()
    if sum(len(table.get(c, c)) for c in body) > limit:
        raise ValueError("Expanded input exceeds size limit")
    return body.translate(translation())
