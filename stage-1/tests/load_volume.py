"""Max-volume timing: plan latency, export/import, cold start (WAL replay)."""
import json, random, sys, tempfile, time, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.engine import Engine

rng = random.Random(3)
tmp = tempfile.mkdtemp()
e = Engine(tmp, fsync=True)
H = {"authorization": "Bearer f"}
reset = {"teams": [{"team_id": "t%d" % i, "token": "tt%d" % i} for i in range(20)],
         "deployments": [{"deployment_id": "d%03d" % i, "team_id": "t%d" % (i % 20),
                          "criticality": rng.randint(1, 5), "windows": list(range(7))}
                         for i in range(300)],
         "feed_token": "f", "scanner_token": "s", "ops_token": "o"}
assert e.handle("POST", "/_test/reset", {}, {}, json.dumps(reset).encode())[0] == 204
n = [0]
def post(path, body, tok):
    n[0] += 1
    st, r = e.handle("POST", path, {}, {"authorization": "Bearer " + tok, "idempotency-key": "k%d" % n[0]}, json.dumps(body).encode())
    return st, r
pk = ["p%02d" % i for i in range(100)]
for p in pk:
    for v in range(30):
        assert post("/releases", {"package": p, "version": "1.%d.0" % v, "day": 0}, "f")[0] == 201
for d in range(300):
    pkgs = rng.sample(pk, 30)
    assert post("/deployments/d%03d/scans" % d, {"day": 0, "packages": [{"package": p, "version": "1.%d.0" % rng.randrange(30)} for p in pkgs]}, "s")[0] == 200
for a in range(600):
    lo = rng.randrange(25)
    assert post("/advisories", {"advisory_id": "A%03d" % a, "package": rng.choice(pk), "ranges": [{"introduced": "1.%d.0" % lo, "fixed": "1.%d.0" % (lo + rng.randint(1, 5))}], "severity": rng.randint(0, 100), "likelihood": rng.randint(0, 1000), "day": 1}, "f")[0] == 201
t = time.time()
for day in range(1, 181):
    for d in range(300):
        pkgs = rng.sample(pk, 30)
        post("/deployments/d%03d/scans" % d, {"day": day, "packages": [{"package": p, "version": "1.%d.0" % rng.randrange(30)} for p in pkgs]}, "s")
print("54k scans %.1fs" % (time.time() - t))
t = time.time(); st, r = post("/plans", {"day": 181, "slots": 1000}, "o"); print("plan", st, len(r["plan"]["upgrades"]), "%.3fs" % (time.time() - t))
t = time.time(); st, r = e.handle("GET", "/summary", {}, {"authorization": "Bearer o"}, b""); print("summary", r, "%.3fs" % (time.time() - t))
t = time.time(); st, doc = e.handle("GET", "/_test/export", {}, {}, b""); raw = json.dumps(doc).encode(); print("export %.3fs %d bytes" % (time.time() - t, len(raw)))
t = time.time(); st, _ = e.handle("POST", "/_test/import", {}, {}, raw); print("import", st, "%.3fs" % (time.time() - t))
t = time.time(); Engine(tmp); print("cold start %.3fs" % (time.time() - t), os.path.getsize(os.path.join(tmp, "wal.jsonl")))

# slowest single request with 50 requests in flight (real HTTP, fsync on), full volume
import http.client, threading
from concurrent.futures import ThreadPoolExecutor
from app import main as appmain
e2 = Engine(tmp, fsync=True)
appmain.tune_gc()
appmain.Handler.engine = e2
srv = appmain.Server(("127.0.0.1", 0), appmain.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
lat = []
def worker(w):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    for i in range(40):
        kind = (w + i) % 5
        t = time.time()
        if kind == 0:
            conn.request("GET", "/exposures?limit=500", headers={"Authorization": "Bearer o"})
        elif kind == 1:
            conn.request("GET", "/summary", headers={"Authorization": "Bearer o"})
        elif kind == 2:
            d = (w * 7 + i) % 300
            body = json.dumps({"day": 182, "packages": [{"package": p, "version": "1.%d.0" % ((w + i) % 30)} for p in pk[:30]]})
            conn.request("POST", "/deployments/d%03d/scans" % d, body=body, headers={"Authorization": "Bearer s", "Idempotency-Key": "w%d-%d" % (w, i)})
        elif kind == 3:
            body = json.dumps({"package": "n%d" % w, "version": "1.%d.0" % i, "day": 182})
            conn.request("POST", "/releases", body=body, headers={"Authorization": "Bearer f", "Idempotency-Key": "r%d-%d" % (w, i)})
        else:
            conn.request("GET", "/deployments/d%03d" % (i % 300), headers={"Authorization": "Bearer o"})
        r = conn.getresponse(); r.read()
        lat.append(time.time() - t)
with ThreadPoolExecutor(50) as pool:
    list(pool.map(worker, range(50)))
lat.sort()
print("50 in flight: %d requests, p50 %.3fs p99 %.3fs max %.3fs" % (len(lat), lat[len(lat) // 2], lat[int(len(lat) * .99)], lat[-1]))
srv.shutdown()
