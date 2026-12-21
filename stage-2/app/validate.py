"""Input validation helpers (spec sections 3 and 4 of stage 1; ecosystems of stage 2).
All failures raise ApiError 422 unless stated."""
import re

from . import versions

ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
PKG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
DEFAULT_ECO = "plain"


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


def invalid(message):
    return ApiError(422, "validation_failed", message)


def is_int(x):
    return type(x) is int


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


def need_ecosystem(body):
    """The ecosystem named by an optional `ecosystem` field; absent means plain."""
    if "ecosystem" not in body:
        return DEFAULT_ECO
    eco = body["ecosystem"]
    if not isinstance(eco, str) or eco not in versions.ECOSYSTEMS:
        raise invalid("ecosystem must be one of plain, wren, heron, crane")
    return eco


def need_version(value, eco=DEFAULT_ECO):
    """Version text of ecosystem `eco`; returns (text, Ver)."""
    v = versions.make(eco, value)
    if v is None:
        raise invalid("not a version of ecosystem %s" % eco)
    return value, v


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


def clean_ranges(eco, value):
    """Validate advisory ranges of ecosystem `eco`.
    Returns (stored_json_ranges, parsed) where parsed is [(lo Ver|None, hi Ver|None)]."""
    if not isinstance(value, list) or not 1 <= len(value) <= 10:
        raise invalid("ranges holds 1 to 10 ranges")
    stored, parsed = [], []
    for r in value:
        need_object(r, ("introduced", "fixed"))
        lo, hi = r["introduced"], r["fixed"]
        plo = None if lo is None else need_version(lo, eco)[1]
        phi = None if hi is None else need_version(hi, eco)[1]
        if plo is not None and phi is not None and not plo < phi:
            raise invalid("introduced must be older than fixed")
        stored.append({"introduced": lo, "fixed": hi})
        parsed.append((plo, phi))
    return stored, parsed


def in_ranges(ver, parsed):
    for lo, hi in parsed:
        if (lo is None or not ver < lo) and (hi is None or ver < hi):
            return True
    return False
