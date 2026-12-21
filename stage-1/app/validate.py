"""Input validation helpers (spec section 3 and 4). All failures raise ApiError 422."""
import re

ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
PKG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
VER_RE = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


def invalid(message):
    return ApiError(422, "validation_failed", message)


def is_int(x):
    return type(x) is int


def parse_version(text):
    """Return a tuple of ints, or None when `text` is not a version."""
    if not isinstance(text, str):
        return None
    m = VER_RE.fullmatch(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def need_object(body, required, optional=()):
    if not isinstance(body, dict):
        raise invalid("body must be a JSON object")
    for k in body:
        if k not in required and k not in optional:
            raise invalid("unknown field %r" % (k,))
    for k in required:
        if k not in body:
            raise invalid("missing field %r" % (k,))
    return body


def day_of(body):
    d = body.get("day")
    if not is_int(d) or d < 0:
        raise invalid("day must be an integer >= 0")
    return d


def need_id(value, name):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise invalid("%s is not a valid id" % name)
    return value


def need_package(value):
    if not isinstance(value, str) or not PKG_RE.fullmatch(value):
        raise invalid("package is not a valid name")
    return value


def need_version(value):
    v = parse_version(value)
    if v is None:
        raise invalid("not a version")
    return v


def need_criticality(value):
    if not is_int(value) or not 1 <= value <= 5:
        raise invalid("criticality must be an integer 1..5")
    return value


def need_windows(value):
    if not isinstance(value, list) or not value:
        raise invalid("windows must be a non-empty list")
    for w in value:
        if not is_int(w) or not 0 <= w <= 6:
            raise invalid("windows are integers 0..6")
    if len(set(value)) != len(value):
        raise invalid("windows must be distinct")
    return list(value)


def need_token(value):
    if not isinstance(value, str) or not value:
        raise invalid("token must be a non-empty string")
    return value


def clean_ranges(value):
    """Validate advisory ranges; return (stored_json_ranges, parsed_tuples)."""
    if not isinstance(value, list) or not 1 <= len(value) <= 10:
        raise invalid("ranges holds 1 to 10 ranges")
    stored, parsed = [], []
    for r in value:
        need_object(r, ("introduced", "fixed"))
        lo, hi = r["introduced"], r["fixed"]
        plo = None if lo is None else need_version(lo)
        phi = None if hi is None else need_version(hi)
        if plo is not None and phi is not None and not plo < phi:
            raise invalid("introduced must be older than fixed")
        stored.append({"introduced": lo, "fixed": hi})
        parsed.append((plo, phi))
    return stored, parsed


def in_ranges(vt, parsed):
    for lo, hi in parsed:
        if (lo is None or vt >= lo) and (hi is None or vt < hi):
            return True
    return False
