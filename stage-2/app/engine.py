"""Request handling: routing, the check order of spec section 4, idempotency, durability."""
import hashlib
import json
import os
import re
import threading

from . import planner, versions
from .dashboard import PAGE
from .state import State, canonical
from .validate import (ApiError, ID_RE, clean_ranges, day_of, invalid, is_int, need_criticality,
                       need_ecosystem, need_id, need_object, need_package, need_token,
                       need_version, need_windows)

FORMAT = "exposure-stage-1-export"

# name, method, path regex, callers allowed
class Raw:
    """A non-JSON response body (the dashboard page)."""
    def __init__(self, content_type, body):
        self.content_type = content_type
        self.body = body


ROUTES = [
    ("release", "POST", r"/releases", ("feed",)),
    ("yank", "POST", r"/yanks", ("feed",)),
    ("freeze", "POST", r"/freezes", ("ops", "team")),
    ("advisory", "POST", r"/advisories", ("feed",)),
    ("exploited", "POST", r"/advisories/([^/]+)/exploited", ("feed",)),
    ("get_advisory", "GET", r"/advisories/([^/]+)", ("ops",)),
    ("scan", "POST", r"/deployments/([^/]+)/scans", ("scanner",)),
    ("change", "POST", r"/deployments/([^/]+)/changes", ("ops",)),
    ("get_deployment", "GET", r"/deployments/([^/]+)", ("ops", "team")),
    ("exposures", "GET", r"/exposures", ("ops", "team")),
    ("plan", "POST", r"/plans", ("ops",)),
    ("token", "POST", r"/tokens", ("ops",)),
    ("summary", "GET", r"/summary", ("ops",)),
]
ROUTES = [(n, m, re.compile(p), a) for n, m, p, a in ROUTES]
IDEMPOTENT = {"release", "advisory", "exploited", "scan", "change", "token", "plan", "yank",
              "freeze"}


def err(status, code, message=""):
    return status, {"error": {"code": code, "message": message or code}}


def _no_dupes(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


def body_canon(raw):
    """(parsed body, canonical text). Unparsable bodies compare by their raw text."""
    try:
        body = parse_json(raw)
    except ApiError:
        return None, "raw:" + raw.decode("utf-8", "replace")
    return body, canonical(body)


def parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dupes)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise invalid("body is not valid JSON")


# ---- body validators (return nothing, raise ApiError 422) ----------------------------------

def v_release(b):
    need_object(b, ("package", "version", "day"), ("ecosystem",))
    eco = need_ecosystem(b)
    need_package(b["package"])
    need_version(b["version"], eco)
    day_of(b)


def v_yank(b):
    need_object(b, ("package", "version", "day"), ("ecosystem",))
    eco = need_ecosystem(b)
    need_package(b["package"])
    need_version(b["version"], eco)
    day_of(b)


def v_freeze(b):
    need_object(b, ("deployment_id", "from", "until", "day"))
    need_id(b["deployment_id"], "deployment_id")
    day = day_of(b)
    for k in ("from", "until"):
        if not is_int(b[k]) or b[k] < 0:
            raise invalid("%s must be an integer >= 0" % k)
    if b["from"] < day:
        raise invalid("from must be >= day")
    if b["until"] < b["from"]:
        raise invalid("until must be >= from")


def v_advisory(b):
    need_object(b, ("advisory_id", "package", "ranges", "severity", "likelihood", "day"),
                ("ecosystem",))
    need_id(b["advisory_id"], "advisory_id")
    eco = need_ecosystem(b)
    need_package(b["package"])
    clean_ranges(eco, b["ranges"])
    if not is_int(b["severity"]) or not 0 <= b["severity"] <= 100:
        raise invalid("severity must be an integer 0..100")
    if not is_int(b["likelihood"]) or not 0 <= b["likelihood"] <= 1000:
        raise invalid("likelihood must be an integer 0..1000")
    day_of(b)


def v_exploited(b):
    need_object(b, ("day",))
    day_of(b)


def v_scan(b):
    need_object(b, ("day", "packages"))
    day_of(b)
    if not isinstance(b["packages"], list):
        raise invalid("packages must be a list")
    seen = set()
    for p in b["packages"]:
        need_object(p, ("package", "version"), ("ecosystem",))
        eco = need_ecosystem(p)
        need_package(p["package"])
        need_version(p["version"], eco)
        if (eco, p["package"]) in seen:
            raise invalid("package listed twice")
        seen.add((eco, p["package"]))


def v_change(b):
    need_object(b, ("day",), ("criticality", "windows"))
    day_of(b)
    if "criticality" not in b and "windows" not in b:
        raise invalid("a change needs criticality or windows")
    if "criticality" in b:
        need_criticality(b["criticality"])
    if "windows" in b:
        need_windows(b["windows"])


def v_plan(b):
    need_object(b, ("day", "slots"))
    day_of(b)
    if not is_int(b["slots"]) or not 0 <= b["slots"] <= 1000:
        raise invalid("slots must be an integer 0..1000")


def v_token(b):
    # c6190a7 design/stage-1-token-schema.md: team_id required; exactly one of
    # role=="team", feed==true, scanner==true.
    need_object(b, ("token", "day", "team_id"), ("role", "feed", "scanner"))
    need_token(b["token"])
    day_of(b)
    need_id(b["team_id"], "team_id")
    sel = [k for k in ("role", "feed", "scanner") if k in b]
    if len(sel) != 1:
        raise invalid("name exactly one of role, feed or scanner")
    if "role" in b and b["role"] != "team":
        raise invalid("role must be team")
    if "feed" in b and b["feed"] is not True:
        raise invalid("feed must be true")
    if "scanner" in b and b["scanner"] is not True:
        raise invalid("scanner must be true")


VALIDATORS = {"release": v_release, "advisory": v_advisory, "exploited": v_exploited,
              "scan": v_scan, "change": v_change, "plan": v_plan, "token": v_token,
              "yank": v_yank, "freeze": v_freeze}


def validate_reset(b):
    need_object(b, ("teams", "deployments", "feed_token", "scanner_token", "ops_token"))
    tokens = []
    if not isinstance(b["teams"], list) or not isinstance(b["deployments"], list):
        raise invalid("teams and deployments must be lists")
    team_ids = set()
    for t in b["teams"]:
        need_object(t, ("team_id", "token"))
        need_id(t["team_id"], "team_id")
        need_token(t["token"])
        if t["team_id"] in team_ids:
            raise invalid("duplicate team_id")
        team_ids.add(t["team_id"])
        tokens.append(t["token"])
    for k in ("feed_token", "scanner_token", "ops_token"):
        need_token(b[k])
        tokens.append(b[k])
    if len(set(tokens)) != len(tokens):
        raise invalid("tokens must be unique")
    dep_ids = set()
    for d in b["deployments"]:
        need_object(d, ("deployment_id", "team_id", "criticality", "windows"))
        need_id(d["deployment_id"], "deployment_id")
        if d["deployment_id"] in dep_ids:
            raise invalid("duplicate deployment_id")
        dep_ids.add(d["deployment_id"])
        need_id(d["team_id"], "team_id")
        if d["team_id"] not in team_ids:
            raise invalid("deployment team is not a listed team")
        need_criticality(d["criticality"])
        need_windows(d["windows"])


class Engine:
    def __init__(self, data_dir, fsync=False):
        self.lock = threading.RLock()
        self.dir = data_dir
        self.fsync = fsync
        self.written = 0            # records appended so far
        self.synced = 0             # records known to be on disk
        self.sync_lock = threading.Lock()
        self.wal_path = os.path.join(data_dir, "wal.jsonl")
        os.makedirs(data_dir, exist_ok=True)
        self.state = None
        self.fd = None
        self._load()

    # ---- durability -------------------------------------------------------------------

    def _load(self):
        if not os.path.exists(self.wal_path):
            return
        with open(self.wal_path, "rb") as f:
            data = f.read()
        good = 0
        state = None
        pos = 0
        line_no = 1
        while pos < len(data):
            nl = data.find(b"\n", pos)
            if nl < 0:
                break               # torn final line: its response was never sent
            line = data[pos:nl]
            try:
                rec = json.loads(line.decode("utf-8"))
                if rec["t"] == "reset":
                    state = State(rec["b"])
                else:
                    state.replay(rec)
            except Exception as exc:
                # A complete line that does not replay is corruption, not a torn write (a torn
                # write leaves a prefix with no newline). Later lines hold acknowledged state,
                # so refuse to start rather than drop them.
                raise RuntimeError("write-ahead log is corrupt at line %d (%s); refusing to "
                                   "start, nothing was changed" % (line_no, exc))
            pos = nl + 1
            good = pos
            line_no += 1
        if good != len(data):
            with open(self.wal_path, "r+b") as f:
                f.truncate(good)
        self.state = state
        if state is not None:
            self.fd = os.open(self.wal_path, os.O_WRONLY | os.O_APPEND)

    def _append(self, rec):
        line = (json.dumps(rec, separators=(",", ":")) + "\n").encode("utf-8")
        view = memoryview(line)
        while view:
            n = os.write(self.fd, view)
            view = view[n:]
        self.written += 1

    def _sync(self, upto):
        """Group commit: make every record up to `upto` durable before its response is sent."""
        with self.sync_lock:
            if self.synced >= upto:
                return
            target, fd = self.written, self.fd
            try:
                os.fsync(fd)
            except OSError:
                pass
            self.synced = max(self.synced, target)

    def _rewrite(self, state):
        """Atomically replace the log with one describing `state`."""
        tmp = self.wal_path + ".tmp"
        with open(tmp, "wb") as f:
            f.write((json.dumps({"t": "reset", "b": state.reset}, separators=(",", ":"))
                     + "\n").encode("utf-8"))
            for rec in state.ops:
                f.write((json.dumps(rec, separators=(",", ":")) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.wal_path)
        try:
            dfd = os.open(self.dir, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
        if self.fd is not None:
            os.close(self.fd)
        self.fd = os.open(self.wal_path, os.O_WRONLY | os.O_APPEND)
        self.state = state

    # ---- entry point ------------------------------------------------------------------

    def handle(self, method, path, query, headers, raw):
        """headers: lower-case dict. Returns (status, body object or None)."""
        try:
            with self.lock:
                before = self.written
                result = self._handle(method, path, query, headers, raw)
                mine = self.written
        except ApiError as e:
            return err(e.status, e.code, e.message)
        if self.fsync and mine > before:
            self._sync(mine)
        return result

    def _handle(self, method, path, query, headers, raw):
        if path == "/health":
            return (200, {"status": "ok"}) if method in ("GET", "HEAD") else \
                err(404, "not_found")
        if path == "/_test/reset":
            return self._reset(method, raw)
        if path == "/_test/export":
            return self._export(method)
        if path == "/_test/import":
            return self._import(method, raw)
        if path == "/dashboard":
            if method != "GET":
                return err(404, "not_found")
            return 200, Raw("text/html; charset=utf-8", PAGE.encode("utf-8"))

        route, match, wrong_method = None, None, False
        for name, m, rx, allowed in ROUTES:
            found = rx.fullmatch(path)
            if found:
                if m == method:
                    route, match, callers = name, found, allowed
                    break
                wrong_method = True
        if route is None:
            return err(404, "not_found", "no such endpoint")

        st = self.state
        # 1. token
        auth = headers.get("authorization", "")
        token = None
        if auth[:7].lower() == "bearer ":
            token = auth[7:]
        caller = st.tokens.get(token) if st is not None and token else None
        if caller is None:
            raise ApiError(401, "unauthenticated", "missing or unknown token")
        # 2. what the caller may do
        kind = "team" if caller.startswith("team:") else caller
        if kind not in callers:
            raise ApiError(403, "forbidden", "caller may not do this")
        # 3. ids in the path (reads) ; for writes the pipeline below applies D4
        ident = match.group(1) if match.groups() else None
        if method == "GET":
            self._path_ids(route, caller, kind, ident)
            return self._read(route, caller, kind, ident, query)

        key = headers.get("idempotency-key")
        key_ok = key is not None and 1 <= len(key) <= 200
        body, canon = body_canon(raw)
        prior = st.idem.get((caller, key)) if key_ok else None
        if prior is not None and prior[0] == path and prior[1] == canon:
            return prior[2], prior[3]            # a repeat: the first answer, unchanged
        try:
            self._path_ids(route, caller, kind, ident)
            if not key_ok:
                raise invalid("Idempotency-Key header of 1 to 200 characters is required")
            if canon.startswith("raw:"):
                raise invalid("body is not valid JSON")
            VALIDATORS[route](body)
            if prior is not None:
                raise ApiError(409, "idempotency_key_reuse",
                               "key already used for another request")
            if body["day"] < st.highest:
                raise ApiError(409, "stale_time", "day is lower than the highest accepted day")
            status, resp = self._act(route, ident, body, caller, kind)
        except ApiError as e:
            if not key_ok or prior is not None or e.status not in (404, 409, 422):
                raise
            status, resp = err(e.status, e.code, e.message)
        rec = {"t": "op", "n": route, "c": caller, "k": key, "p": path, "s": status, "r": resp}
        if canon.startswith("raw:"):
            rec["raw"] = raw.decode("utf-8", "replace")
            rec["b"] = None
        else:
            rec["b"] = body
        if ident is not None:
            rec["i"] = ident
        self._append(rec)
        st.ops.append(rec)
        st.idem[(caller, key)] = (path, canon, status, resp)
        if status in (200, 201) and body["day"] > st.highest:
            st.highest = body["day"]
        return status, resp

    def _path_ids(self, route, caller, kind, ident):
        st = self.state
        if route in ("scan", "change", "get_deployment"):
            dep = st.deps.get(ident)
            if dep is None or (kind == "team" and caller != "team:" + dep.team_id):
                raise ApiError(404, "not_found", "unknown deployment")
        elif route in ("exploited", "get_advisory"):
            if ident not in st.advisories:
                raise ApiError(404, "not_found", "unknown advisory")

    # ---- state-dependent parts of mutating requests -----------------------------------------

    def _act(self, route, ident, b, caller, kind):
        st = self.state
        if route == "release":
            eco = b.get("ecosystem", "plain")
            if st.has_release(eco, b["package"], b["version"]):
                raise ApiError(409, "already_released", "version already released")
            st.apply_release(b)
            rel = {"package": b["package"], "version": b["version"], "day": b["day"]}
            if "ecosystem" in b:
                rel = {"ecosystem": eco, **rel}
            return 201, {"release": rel}
        if route == "yank":
            eco = b.get("ecosystem", "plain")
            ver = versions.make(eco, b["version"])
            rec = st.find_release(eco, b["package"], ver)
            if rec is None:
                raise ApiError(409, "unknown_release", "version not released")
            if rec.yank_day is not None:
                raise ApiError(409, "already_yanked", "release already yanked")
            st.apply_yank(b)
            return 200, {"yank": {"ecosystem": eco, "package": b["package"],
                                  "version": rec.text, "day": b["day"]}}
        if route == "freeze":
            dep = st.deps.get(b["deployment_id"])
            if dep is None or (kind == "team" and caller != "team:" + dep.team_id):
                raise ApiError(404, "not_found", "unknown deployment")
            st.apply_freeze(b)
            return 201, {"freeze": {"deployment_id": b["deployment_id"], "from": b["from"],
                                    "until": b["until"], "day": b["day"]}}
        if route == "advisory":
            if b["advisory_id"] in st.advisories:
                raise ApiError(409, "already_exists", "advisory already exists")
            adv = st.apply_advisory(b)
            return 201, {"advisory": dict(adv)}
        if route == "exploited":
            if st.advisories[ident][0]["exploited_day"] is not None:
                raise ApiError(409, "already_exploited", "advisory already exploited")
            return 200, {"advisory": dict(st.apply_exploited(ident, b["day"]))}
        if route == "scan":
            pk = {}
            for p in b["packages"]:
                eco = p.get("ecosystem", "plain")
                if not st.has_release(eco, p["package"], p["version"]):
                    raise ApiError(409, "unknown_release", "package version not released")
                pk[(eco, p["package"])] = p["version"]
            return 200, {"deployment": st.apply_scan(ident, b["day"], pk).json()}
        if route == "change":
            return 200, {"deployment": st.apply_change(ident, b).json()}
        if route == "token":
            if b["team_id"] not in st.team_ids:
                raise ApiError(404, "not_found", "unknown team")
            if b["token"] in st.ever:
                raise ApiError(409, "token_taken", "token is or was held")
            st.apply_token(b)
            return 200, {"token": {"team_id": b["team_id"], "day": b["day"]}}
        if route == "plan":
            if b["day"] in st.plans:
                raise ApiError(409, "already_planned", "a plan exists for that day")
            upgrades = planner.make_plan(st, b["day"], b["slots"])
            plan = {"day": b["day"], "slots": b["slots"], "upgrades": upgrades}
            st.plans[b["day"]] = plan
            return 201, {"plan": plan}
        raise ApiError(500, "internal", "unhandled route")

    # ---- reads ------------------------------------------------------------------------------

    def _read(self, route, caller, kind, ident, query):
        st = self.state
        if route == "get_deployment":
            return 200, {"deployment": st.deps[ident].json()}
        if route == "get_advisory":
            return 200, {"advisory": dict(st.advisories[ident][0])}
        if route == "summary":
            return 200, st.summary()
        # exposures
        for k, v in query.items():
            if len(v) != 1 and k in ("deployment_id", "limit", "after", "ecosystem"):
                raise invalid("repeated query parameter")
        only = query["deployment_id"][0] if "deployment_id" in query else None
        if only is not None:
            dep = st.deps.get(only)
            if dep is None or (kind == "team" and caller != "team:" + dep.team_id):
                raise ApiError(404, "not_found", "unknown deployment")
        limit = 100
        if "limit" in query:
            txt = query["limit"][0]
            if not re.fullmatch(r"[0-9]{1,6}", txt) or not 1 <= int(txt) <= 500:
                raise invalid("limit must be an integer 1..500")
            limit = int(txt)
        after = None
        if "after" in query:
            parts = query["after"][0].split("/")
            if len(parts) != 2 or not ID_RE.fullmatch(parts[0]) or not ID_RE.fullmatch(parts[1]):
                raise invalid("after must be <deployment_id>/<advisory_id>")
            after = (parts[0], parts[1])
        eco_f = None
        if "ecosystem" in query:
            eco_f = query["ecosystem"][0]
            if eco_f not in versions.ECOSYSTEMS:
                raise invalid("ecosystem must be one of plain, wren, heron, crane")
        out, more = [], False
        for dep_id in st.dep_order:
            if only is not None and dep_id != only:
                continue
            if after is not None and dep_id < after[0]:
                continue
            dep = st.deps[dep_id]
            if kind == "team" and caller != "team:" + dep.team_id:
                continue
            exps = st.exposures[dep_id]
            for aid in sorted(exps):
                if after is not None and (dep_id, aid) <= after:
                    continue
                if eco_f is not None and exps[aid]["ecosystem"] != eco_f:
                    continue
                if len(out) == limit:
                    more = True
                    break
                out.append(st.exposure_json(dep_id, aid, exps[aid]))
            if more:
                break
        return 200, {"exposures": out, "has_more": more}

    # ---- /_test --------------------------------------------------------------------------------

    def _reset(self, method, raw):
        if method != "POST":
            return err(404, "not_found")
        body = parse_json(raw)
        validate_reset(body)
        self._rewrite(State(body))
        return 204, None

    def _export(self, method):
        if method != "GET":
            return err(404, "not_found")
        st = self.state
        if st is None:
            return err(409, "not_ready", "service has not been reset")
        return 200, self._document(st)

    def _document(self, st):
        core = {"reset": st.reset, "operations": st.ops}
        digest = hashlib.sha256(canonical(core).encode("utf-8")).hexdigest()
        return {"format": FORMAT, "version": 2, "digest": digest, **core,
                "highest_day": st.highest,
                "deployments": [st.deps[d].json() for d in st.dep_order],
                "releases": [{"ecosystem": e, "package": p, "version": r.text}
                             for e, p in sorted(st.releases) for r in st.releases[(e, p)]],
                "advisories": [dict(st.advisories[a][0]) for a in sorted(st.advisories)],
                "exposures": [st.exposure_json(d, a, st.exposures[d][a])
                              for d in st.dep_order for a in sorted(st.exposures[d])],
                "plans": [st.plans[d] for d in sorted(st.plans)],
                "tokens": sorted(st.ever)}

    def _import(self, method, raw):
        if method != "POST":
            return err(404, "not_found")
        try:
            doc = parse_json(raw)
            if not isinstance(doc, dict) or doc.get("format") != FORMAT or \
                    doc.get("version") not in (1, 2):
                raise invalid("not an export document")
            validate_reset(doc["reset"])
            ops = doc["operations"]
            if not isinstance(ops, list):
                raise invalid("bad operations")
            core = {"reset": doc["reset"], "operations": ops}
            if doc.get("digest") != hashlib.sha256(canonical(core).encode()).hexdigest():
                raise invalid("digest mismatch")
            if doc["version"] == 1 and _mentions_ecosystem(doc["reset"], ops):
                raise invalid("a stage-1 document names no ecosystem")
            state = State(doc["reset"])
            for rec in ops:
                if not isinstance(rec, dict) or rec.get("t") != "op":
                    raise invalid("bad operation")
                state.replay(rec)
            if doc["version"] == 2:
                rebuilt = self._document(state)
                if rebuilt != doc:
                    raise invalid("document is inconsistent")
        except ApiError:
            raise
        except Exception:
            raise invalid("not an export document")
        self._rewrite(state)
        return 204, None


def _mentions_ecosystem(*parts):
    """True when any object in the parts has an `ecosystem` key (a stage-1 document has none)."""
    stack = list(parts)
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if "ecosystem" in x:
                return True
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return False
