"""Experimental transport for Kern. The decoder does not need tiktoken."""

import hashlib
import json
import re
from collections import defaultdict, deque
from functools import lru_cache
from itertools import accumulate
from pathlib import Path
from string import ascii_uppercase


DEFAULT_MAX_PACKED_CHARS = 8_000_000
TOKENIZERS = ("cl100k_base", "o200k_base")
ATOM = re.compile(r"\w+|[^\w]")
WORD = re.compile(r"\w+")
PATH = re.compile(r"\w+(?:\.\w+)*")
MARKS = "@$~"
# No public table begins with punctuation. Each mode occupies one BPE token
# in isolation under both encodings. Costs in context are measured separately.
MODES = {"`:": (None, 0), "`.": (WORD, 4), "`,": (PATH, 4), "`;": (WORD, 7)}
SHARED = {"`:": "`)", "`.": "`]", "`,": "`}", "`;": "``"}
PLAIN = {value: key for key, value in SHARED.items()}
TABLE_SHA256 = "5347df08635e3b0f7d6719fd4859439479326d0efafeab2f508fb1b870a332fb"


@lru_cache(maxsize=1)
def phrases():
    data = Path(__file__).with_name("phrases.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != TABLE_SHA256:
        raise ValueError("Incompatible dense dictionary")
    return json.loads(data)


@lru_cache(maxsize=1)
def _trie():
    root = {}
    for glyph, value in phrases().items():
        branch = root
        for byte in value.encode():
            branch = branch.setdefault(byte, {})
        branch[None] = glyph
    return root


def _substitute(body):
    """Maximize saved BPE tokens over disjoint phrases with joint boundaries."""
    offsets = []
    for enc in _encodings():
        tokens = enc.decode_tokens_bytes(enc.encode_ordinary(body))
        offsets.append({x: k for k, x in enumerate(accumulate(map(len, tokens), initial=0))})
    cuts = {pos: a + offsets[1][pos] for pos, a in offsets[0].items() if pos in offsets[1]}
    data = body.encode()
    best = [0] * (len(data) + 1)
    jumps = {}
    for i in reversed(range(len(data))):
        best[i] = best[i + 1]
        if i not in cuts:
            continue
        branch = _trie()
        j = i
        while j < len(data) and (branch := branch.get(data[j])):
            j += 1
            if None in branch and j in cuts:
                # One shared glyph costs one token in each encoding in isolation.
                gain = cuts[j] - cuts[i] - 2
                if gain + best[j] > best[i]:
                    best[i] = gain + best[j]
                    jumps[i] = j, branch[None]
    if not jumps:
        return None
    out = bytearray()
    i = 0
    while i < len(data):
        if i in jumps:
            i, glyph = jumps[i]
            out.extend(glyph.encode())
        else:
            out.append(data[i])
            i += 1
    return out.decode()


@lru_cache(maxsize=1)
def _encodings():
    import tiktoken
    return [tiktoken.get_encoding(name) for name in TOKENIZERS]


def _cost(text):
    return tuple(len(enc.encode_ordinary(text)) for enc in _encodings())


_short_cost = lru_cache(maxsize=32768)(_cost)


def counts(text):
    return _short_cost(text) if len(text) <= 4096 else _cost(text)


def _check(size, limit):
    if size > limit:
        raise ValueError("Expanded Kern exceeds character limit")


def _names(text, pattern, minimum, *, decode=False, limit=DEFAULT_MAX_PACKED_CHARS):
    """Assign A..Z to the first 26 distinct terms meeting the length threshold."""
    terms = {}
    aliases = {}
    size = len(text)
    pieces = []
    cursor = 0
    for match in pattern.finditer(text):
        term = match.group()
        value = term
        if term in aliases:
            if not decode:  # A literal would collide with a live alias.
                return None
            value = aliases[term]
            size += len(value) - 1
            _check(size, limit)
        elif term in terms:
            if not decode:
                value = terms[term]
        elif len(term) >= minimum and len(terms) < len(ascii_uppercase):
            alias = ascii_uppercase[len(terms)]
            terms[term] = alias
            aliases[alias] = term
        pieces.extend((text[cursor:match.start()], value))
        cursor = match.end()
    pieces.append(text[cursor:])
    return "".join(pieces)


def _expand(body, limit):
    units = []
    cursor = size = 0
    while cursor < len(body):
        mark = body[cursor]
        if mark not in MARKS or body.startswith(mark * 2, cursor):
            m = ATOM.match(body, cursor)
            literal = m.group()
            size += len(literal)
            _check(size, limit)
            units.append(literal)
            cursor = m.end() + int(mark in MARKS)
            continue
        width = 3 if mark == "@" else 6
        digits = body[cursor + 1:cursor + 1 + width]
        if len(digits) != width or not digits.isascii() or not digits.isdecimal():
            raise ValueError("Malformed copy")
        cursor += 1 + width
        change = -1
        replacement = ""
        if mark == "@":
            d, n = divmod(int(digits), 20)
            distance, length = d + 1, n + 1
        elif mark == "$":
            distance, length = int(digits[:3]), int(digits[3:])
        else:
            distance, length, change = (int(digits[i:i + 2]) for i in (0, 2, 4))
            patch = ATOM.match(body, cursor)
            if not patch or not 0 < change < length - 1:
                raise ValueError("Malformed substitution")
            replacement = patch.group()
            cursor = patch.end()
        if not 1 <= distance <= len(units) or length == 0:
            raise ValueError("Copy outside history")
        for j in range(length):
            value = replacement if j == change else units[-distance]
            size += len(value)
            _check(size, limit)
            units.append(value)
    return "".join(units)


def unpack_dense(text, *, max_chars=DEFAULT_MAX_PACKED_CHARS):
    """Read a dense message or any public Kern representation."""
    _check(len(text), max_chars)
    if not text.startswith("`"):
        return text
    header, body = text[:2], text[2:]
    if header in PLAIN:
        table = phrases()
        _check(sum(len(table.get(c, c)) for c in body), max_chars)
        body = body.translate(str.maketrans(table))
        header = PLAIN[header]
    elif header not in MODES:
        from kern_packing import unpack_kern
        return unpack_kern(text, max_chars=max_chars)
    pattern, minimum = MODES[header]
    body = _expand(body, max_chars)
    return _names(body, pattern, minimum, decode=True, limit=max_chars) if pattern else body


def _matches(units):
    """Find runs along alignment diagonals, optionally crossing one mismatch."""
    history = defaultdict(lambda: deque(maxlen=8))
    size = len(units)
    for i in range(size - 1):
        key = (units[i], units[i + 1])
        best_short = best_long = 0
        candidates = []
        for start in reversed(history[key]):
            distance = i - start
            if distance > 999:
                break
            end = min(size - i, 999)
            n = 2
            while n < end and units[i + n] == units[start + n]:
                n += 1
            if distance <= 50 and min(n, 20) > best_short:
                best_short = min(n, 20)
                code = (distance - 1) * 20 + best_short - 1
                candidates.append((best_short, f"@{code:03}"))
            if n > best_long and (distance > 50 or n > 20):
                best_long = n
                candidates.append((n, f"${distance:03}{n:03}"))
            # Store the changed atom literally. Don't join a replacement word
            # to the following literal word during decoding.
            if distance <= 99 and n + 3 <= min(end, 99):
                k = n + 1
                while k < min(end, 99) and units[i + k] == units[start + k]:
                    k += 1
                change = units[i + n]
                if k >= n + 3 and not (i + k < size and WORD.match(change)
                                       and WORD.match(units[i + k])):
                    candidates.append((k, f"~{distance:02}{k:02}{n:02}{change}"))
            if n == end:
                break
        history[key].append(i)
        if candidates:
            yield i, candidates


def _escape(unit):
    return unit * 2 if unit in MARKS else unit


def _copies(text):
    """Schedule non-overlapping intervals. Score edges with one atom of context."""
    units = ATOM.findall(text)
    edges = {}
    has_edits = False
    for i, choices in _matches(units):
        left = units[i - 1] if i else ""
        for length, ref in choices:
            end = i + length
            right = units[end] if end < len(units) else ""
            before = left + "".join(units[i:end]) + right
            gain = sum(counts(before)) - sum(counts(left + ref + right))
            if gain > 0:
                edges.setdefault(i, []).append((end, ref, gain))
                has_edits |= ref.startswith("~")
    if not edges:
        return
    for edits in range(1 + has_edits):
        best = [0] * (len(units) + 1)
        jumps = {}
        for i in reversed(range(len(units))):
            best[i] = best[i + 1]
            for end, ref, gain in edges.get(i, ()):
                if not edits and ref.startswith("~"):
                    continue
                if gain + best[end] > best[i]:
                    best[i] = gain + best[end]
                    jumps[i] = end, ref
        if not jumps:
            continue
        i = 0
        pieces = []
        while i < len(units):
            if i in jumps:
                i, ref = jumps[i]
                pieces.append(ref)
            else:
                pieces.append(_escape(units[i]))
                i += 1
        yield bool(edits), "".join(pieces)


def candidates(raw, *, shared=True):
    """Generate independent proposals for ablation and whole-message scoring."""
    shared = shared and phrases().keys().isdisjoint(raw)
    seen = set()
    for header, (pattern, minimum) in MODES.items():
        body = _names(raw, pattern, minimum) if pattern else raw
        if body is None or body in seen:
            continue
        seen.add(body)
        proposals = {"".join(map(_escape, body)): "names" if pattern else "raw"}
        family = "hybrid" if pattern else "copies"
        for edits, proposal in _copies(body):
            proposals.setdefault(proposal, family + ("_edit" if edits else ""))
        for proposal, name in proposals.items():
            if name != "raw":
                yield name, header + proposal
            if shared:
                coded = _substitute(proposal)
                if coded:
                    yield "shared_" + name, SHARED[header] + coded


def select(raw, baseline, proposals):
    """Select the lowest total among proposals that never regress either BPE."""
    limit = counts(baseline)
    best = sum(limit)
    winner, encoded = "public", baseline
    for name, text in proposals:
        cost = counts(text)
        if sum(cost) >= best or any(a > b for a, b in zip(cost, limit)):
            continue
        if len(text) <= DEFAULT_MAX_PACKED_CHARS and unpack_dense(text) == raw:
            best = sum(cost)
            winner, encoded = name, text
    return winner, encoded


def pack_dense(raw, *, shared=True):
    """Accept uncompressed Kern and return a dense or public representation."""
    _check(len(raw), DEFAULT_MAX_PACKED_CHARS)
    if raw.startswith("`"):
        raise ValueError("Expected plain Kern, not a packed message")
    try:
        from kern_packing import pack_kern
    except ModuleNotFoundError as exc:
        if exc.name != "kern_packing":
            raise
        baseline = raw  # Standalone use on older Kern checkouts.
    else:
        baseline = pack_kern(raw)
    return select(raw, baseline, candidates(raw, shared=shared))[1]


if __name__ == "__main__":
    import argparse
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decode", action="store_true")
    parser.add_argument("--no-dictionary", action="store_true")
    args = parser.parse_args()
    source = sys.stdin.buffer.read().decode()
    result = unpack_dense(source) if args.decode else pack_dense(source, shared=not args.no_dictionary)
    sys.stdout.buffer.write(result.encode())
