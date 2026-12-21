"""Per-ecosystem version text: parsing, order and equality (stage-2 spec, "Versions").

Each parser returns an opaque, comparable key or None when the text is not a version of that
ecosystem. Two versions are the same when their keys are equal (neither is older). The text
itself is kept as written by the caller; only the key is used for order and equality.
"""
import functools
import re

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
MAX_TEXT = 64

NUM = r"(0|[1-9][0-9]{0,8})"
ALNUM = r"[0-9A-Za-z-]+"

PLAIN_RE = re.compile(NUM + r"\." + NUM + r"\." + NUM)
WREN_RE = re.compile(
    r"(?P<core>" + NUM + r"\." + NUM + r"\." + NUM + r")"
    r"(?:-(?P<pre>" + ALNUM + r"(?:\." + ALNUM + r")*))?"
    r"(?:\+(?P<build>" + ALNUM + r"(?:\." + ALNUM + r")*))?")
HERON_RE = re.compile(
    r"(?:(?P<epoch>" + NUM + r")!)?"
    r"(?P<rel>" + NUM + r"(?:\." + NUM + r"){0,4})"
    r"(?:(?P<kind>a|b|rc)(?P<kn>" + NUM + r")|\.(?P<pk>post|dev)(?P<pn>" + NUM + r"))?")
CRANE_RE = re.compile(
    r"(?:(?P<epoch>" + NUM + r"):)?"
    r"(?P<up>[0-9][0-9A-Za-z.+~]*)"
    r"(?:-(?P<rev>[0-9A-Za-z.+~]+))?")
DIGIT_RUN = re.compile(r"[0-9]{1,9}")


def _num(text):
    return int(text)


def _plain(text):
    m = PLAIN_RE.fullmatch(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _wren(text):
    m = WREN_RE.fullmatch(text)
    if not m:
        return None
    core = tuple(int(x) for x in m.group("core").split("."))
    pre = m.group("pre")
    if pre is None:
        pre_key = (1,)                          # no pre-release is newer than any pre-release
    else:
        ids = []
        for ident in pre.split("."):
            if ident.isdigit():
                if not re.fullmatch(NUM, ident):
                    return None                 # a numeric identifier must be a number
                ids.append((1, int(ident), ""))       # numeric
            else:
                ids.append((0, 0, ident))             # alphanumeric
        pre_key = (0, tuple(ids))
    return (core, pre_key)                      # build metadata is ignored


def _heron_rank(kind, num):
    return {"dev": (0, num), "a": (1, num), "b": (2, num), "rc": (3, num),
            "post": (5, num)}[kind]


def _heron(text):
    m = HERON_RE.fullmatch(text)
    if not m:
        return None
    epoch = int(m.group("epoch")) if m.group("epoch") is not None else 0
    rel = [int(x) for x in m.group("rel").split(".")]
    while rel and rel[-1] == 0:
        rel.pop()                               # zero-extension: trailing zeros do not count
    if m.group("kind") is not None:
        rank = _heron_rank(m.group("kind"), int(m.group("kn")))
    elif m.group("pk") is not None:
        rank = _heron_rank(m.group("pk"), int(m.group("pn")))
    else:
        rank = (4, 0)                           # no suffix sits between rc and post
    return (epoch, tuple(rel), rank)


def _runs(text):
    """Alternating runs starting with a non-digit run (possibly empty)."""
    out, i, n = [], 0, len(text)
    while True:
        j = i
        while j < n and not text[j].isdigit():
            j += 1
        out.append(("s", text[i:j]))
        i = j
        while j < n and text[j].isdigit():
            j += 1
        out.append(("d", text[i:j]))
        i = j
        if i >= n:
            break
    return out


def _crane_char(ch):
    if ch == "~":
        return (0, 0)
    if ch == ".":
        return (3, 0)
    if ch == "+":
        return (4, 0)
    return (2, ord(ch))                          # letters, compared as strings


def _crane_cmp_runs(a, b):
    ra, rb = _runs(a), _runs(b)
    for i in range(max(len(ra), len(rb))):
        ka = ra[i] if i < len(ra) else ("s" if i % 2 == 0 else "d", "")
        kb = rb[i] if i < len(rb) else ("s" if i % 2 == 0 else "d", "")
        if ka[0] == "d":
            x, y = int(ka[1] or "0"), int(kb[1] or "0")
            if x != y:
                return -1 if x < y else 1
        else:
            ca = [_crane_char(c) for c in ka[1]] + [(1, 0)]     # end of run
            cb = [_crane_char(c) for c in kb[1]] + [(1, 0)]
            if ca != cb:
                return -1 if ca < cb else 1
    return 0


def _crane(text):
    m = CRANE_RE.fullmatch(text)
    if not m:
        return None
    epoch = int(m.group("epoch")) if m.group("epoch") is not None else 0
    up = m.group("up")
    rev = m.group("rev") if m.group("rev") is not None else "0"
    # digit runs are at most 9 digits
    for part in (up, rev):
        for run in re.findall(r"[0-9]+", part):
            if len(run) > 9:
                return None
    return (epoch, up, rev)


PARSERS = {"plain": _plain, "wren": _wren, "heron": _heron, "crane": _crane}


def parse(ecosystem, text):
    """Key of version text `text` in `ecosystem`, or None when it is not a version there."""
    if not isinstance(text, str) or len(text) > MAX_TEXT or ecosystem not in PARSERS:
        return None
    return PARSERS[ecosystem](text)


def _cmp(a, b):
    return -1 if a < b else (1 if a > b else 0)


def compare(ecosystem, ka, kb):
    """-1, 0 or 1 for two keys of `ecosystem`."""
    if ecosystem == "crane":
        e = _cmp(ka[0], kb[0])
        if e:
            return e
        return _crane_cmp_runs(ka[1], kb[1]) or _crane_cmp_runs(ka[2], kb[2])
    return _cmp(ka, kb)


def sort_key(ecosystem, key):
    """A plain sort key consistent with compare(); used for ordering versions."""
    if ecosystem == "crane":
        return functools.cmp_to_key(lambda x, y: compare("crane", x, y))(key)
    return functools.cmp_to_key(lambda x, y: compare(ecosystem, x, y))(key)


class Ver:
    """A parsed version of one ecosystem. Orders and compares by the ecosystem's rules."""
    __slots__ = ("eco", "key")

    def __init__(self, eco, key):
        self.eco = eco
        self.key = key

    def __lt__(self, other):
        return compare(self.eco, self.key, other.key) < 0

    def __eq__(self, other):
        return compare(self.eco, self.key, other.key) == 0

    __hash__ = None


def make(ecosystem, text):
    """Ver for `text` in `ecosystem`, or None when the text is not a version there."""
    k = parse(ecosystem, text)
    return None if k is None else Ver(ecosystem, k)
