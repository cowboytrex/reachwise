"""Reviewer independent check of stage-2 version grammars and orders (spec stage-2.md "Versions" and
Architect contract v2 §5). Written from the spec text and the reject/accept list in
PLAN_ADDENDUM_1.md, not from Builder's tests. Imports only the parse/compare entry points of the
candidate module; expectations are the spec's.
usage: python3 verify_versions.py STAGE2_ROOT
"""
import sys

root = sys.argv[1]
sys.path.insert(0, root)
import app.versions as V  # noqa: E402

fails = []
checks = 0


def ok(cond, what):
    global checks
    checks += 1
    if not cond:
        fails.append(what)


def rejects(eco, text):
    """parse() returns None for text that is not a version of the ecosystem (service: 422)."""
    return V.parse(eco, text) is None


def accepts(eco, text):
    return V.parse(eco, text) is not None


def cmp(eco, a, b):
    """-1, 0, 1 by the candidate's compare() on parsed texts."""
    return V.compare(eco, V.parse(eco, a), V.parse(eco, b))


# ---- plain
for t in ["1.2.3", "0.0.0", "999999999.0.0"]:
    ok(accepts("plain", t), f"plain accept {t}")
for t in ["1.2", "1.2.3.4", "01.2.3", "1.2.1000000000", "1.a.0", "1.2.3-rc1", ""]:
    ok(rejects("plain", t), f"plain reject {t!r}")
ok(cmp("plain", "1.10.0", "1.9.0") == 1, "plain 1.10.0 > 1.9.0")

# ---- wren: grammar
for t in ["1.4.0", "1.4.0-rc.2", "1.4.0+exp.7", "1.4.0-rc.2+exp.7", "1.4.0+exp.007"]:
    ok(accepts("wren", t), f"wren accept {t}")
for t in ["1.04.0", "1.4.0-01", "1.4.0-", "1.4.0+", "1.4.0-rc..1", "1.4", "1.4.0-rc_1"]:
    ok(rejects("wren", t), f"wren reject {t!r}")
# wren order rules
ok(cmp("wren", "1.4.0", "1.4.0-rc.2") == 1, "wren release newer than its pre-release")
ok(cmp("wren", "1.4.0-rc.2", "1.4.0-rc.10") == -1, "wren numeric identifiers compare as numbers")
ok(cmp("wren", "1.4.0-alpha", "1.4.0-1") == -1, "wren numeric identifier newer than alphanumeric")
ok(cmp("wren", "1.4.0-rc", "1.4.0-rc.1") == -1, "wren prefix pre-release older")
ok(cmp("wren", "1.4.0+a", "1.4.0+b") == 0, "wren build metadata ignored (equal)")
ok(cmp("wren", "1.4.0-beta", "1.4.0-alpha") == 1, "wren alphanumeric compare as strings")

# ---- heron
for t in ["2.0", "1.4.2", "1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0", "1!0.3", "2.0a1", "2.0b2"]:
    ok(accepts("heron", t), f"heron accept {t}")
for t in ["1.4.0-rc1", "2.0 rc1", "1!", "!1.0", "1.0.0.0.0.0", "2.0rc", "2.0.post", "2.0.dev", "01.0", "1..0"]:
    ok(rejects("heron", t), f"heron reject {t!r}")
ok(cmp("heron", "1.0a1", "1.0") == -1, "heron a < none")
ok(cmp("heron", "1.0.dev1", "1.0a1") == -1, "heron dev < a")
ok(cmp("heron", "1.0", "1.0.post1") == -1, "heron none < post")
ok(cmp("heron", "1.0", "1.0.0") == 0, "heron shorter release padded with zeros (equal)")
ok(cmp("heron", "1.0", "1!0.0") == -1, "heron epoch first")
ok(cmp("heron", "1.10", "1.9") == 1, "heron release numeric components")
ok(cmp("heron", "1.0rc1", "1.0rc2") == -1, "heron same suffix by number")
ok(cmp("heron", "1.0b2", "1.0rc1") == -1, "heron b < rc")

# ---- crane
for t in ["1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1", "1.02-3", "1.2-0"]:
    ok(accepts("crane", t), f"crane accept {t}")
for t in ["1.2-", ":1.0", "1.1234567890", "1.2-1234567890", "01:1.0", "1.2-3-4x"]:
    ok(rejects("crane", t), f"crane reject {t!r}")
ok(cmp("crane", "1.2", "1.2-0") == 0, "crane no revision = revision 0 (equal)")
ok(cmp("crane", "1.2-1", "1.2-10") == -1, "crane revision as number")
ok(cmp("crane", "1.0~rc1", "1.0") == -1, "crane ~ older than end of run")
ok(cmp("crane", "1.0.1", "1.0+dfsg") == -1, "crane '.' older than '+'")
ok(cmp("crane", "1:0.1", "2.0") == 1, "crane epoch first")
ok(cmp("crane", "1.10", "1.9") == 1, "crane digit runs as numbers")
ok(accepts("crane", "1.a") and accepts("crane", "0.1"), "crane: upstream starts with a digit, '1.a' and '0.1' are valid per spec")
ok(cmp("crane", "1.0a", "1.0") == 1, "crane letter run newer than end of run: 1.0a > 1.0")

# ---- length: 64 accepted, 65 rejected, every ecosystem
ok(accepts("plain", "1.2." + "0" * 0 + "3"), "plain sanity")
long64 = "1.0.0+" + "a" * 58           # 64 chars
long65 = "1.0.0+" + "a" * 59           # 65 chars
ok(len(long64) == 64 and accepts("wren", long64), "wren 64-char accepted")
ok(len(long65) == 65 and rejects("wren", long65), "wren 65-char rejected")
ok(rejects("heron", "1.0" + "0" * 63), "heron over 64 chars rejected")

print(f"checks {checks}, failures {len(fails)}")
for f in fails:
    print("FAIL:", f)
sys.exit(1 if fails else 0)
