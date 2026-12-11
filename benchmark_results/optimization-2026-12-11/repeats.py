"""Experimental text codecs for emitted Kern and the December 10 symbol table."""

import re
from collections import defaultdict, deque

# The reversible emitter cannot start a program with a backtick followed by !.
# The older symbol table starts with a backtick followed by an alias letter.
PREFIX = "`!"
WORD = re.compile(r"\w+")
PATH = re.compile(r"\w+(?:\.\w+)*")
PATTERNS = {"w": WORD, "p": PATH}
REFERENCE = re.compile(r"`([1-9][0-9]*):([1-9][0-9]*)`")


def initials(text, mode, *, decode=False):
    """Each capital letter recalls the last eligible word/path with that initial."""
    slots = {}
    pieces = []
    end = 0
    for match in PATTERNS[mode].finditer(text):
        term = match.group()
        value = term
        if term in slots:
            if not decode:
                # A literal capital would be read as a reference in this mode.
                return None
            value = slots[term]
        elif len(term) >= 5:
            # Key paths by their last component so unrelated self.* paths can coexist.
            initial = term.rsplit(".", 1)[-1].lstrip("_")[:1].upper()
            if len(initial) == 1 and "A" <= initial <= "Z":
                if not decode and slots.get(initial) == term:
                    value = initial
                slots[initial] = term
        pieces.extend((text[end:match.start()], value))
        end = match.end()
    pieces.append(text[end:])
    return "".join(pieces)


def pack_copies(text, counts):
    """Greedily copy earlier non-overlapping text. Offsets count Unicode code points."""
    positions = defaultdict(lambda: deque(maxlen=8))
    pieces = []
    literal_start = cursor = 0
    while cursor + 12 <= len(text):
        key = text[cursor:cursor + 6]
        length = 0
        distance = 0
        for start in reversed(positions[key]):
            limit = min(cursor - start, len(text) - cursor)
            # Only extend candidates that can beat the longest match so far.
            check = max(length + 1, len(key))
            if limit < check or text[start:start + check] != text[cursor:cursor + check]:
                continue
            size = check
            while size < limit and text[start + size] == text[cursor + size]:
                size += 1
            distance, length = cursor - start, size
        step = 1
        if length >= 12:
            ref = f"`{distance}:{length}`"
            literal = text[cursor:cursor + length]
            if sum(counts(ref)) < sum(counts(literal)):
                pieces.extend((text[literal_start:cursor].replace("`", "``"), ref))
                step = length
                literal_start = cursor + step
        for offset in range(cursor, cursor + step):
            positions[text[offset:offset + 6]].append(offset)
        cursor += step
    if not pieces:
        return None
    pieces.append(text[literal_start:].replace("`", "``"))
    return "".join(pieces)


def unpack_copies(body):
    restored = []
    cursor = 0
    while cursor < len(body):
        tick = body.find("`", cursor)
        if tick == -1:
            restored.extend(body[cursor:])
            break
        restored.extend(body[cursor:tick])
        if body.startswith("``", tick):
            restored.append("`")
            cursor = tick + 2
            continue
        match = REFERENCE.match(body, tick)
        if match is None:
            raise ValueError("Malformed copy reference")
        distance, length = map(int, match.groups())
        start = len(restored) - distance
        if start < 0 or length > distance:
            raise ValueError("Copy extends outside previously decoded text")
        restored.extend(restored[start:start + length])
        cursor = match.end()
    return "".join(restored)


def wrap(mode, body):
    return PREFIX + mode + "\n" + body


def expand(text):
    """Peel experiment layers before passing the text to the old symbol decoder."""
    while text.startswith(PREFIX):
        header, body = text[len(PREFIX):].split("\n", 1)
        if header == "r":
            text = unpack_copies(body)
        else:
            text = initials(body, header, decode=True)
    return text
