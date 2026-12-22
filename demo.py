"""Fill the ReachWise Stage 2 dashboard with data from the official hackathon simulator.

Run from the folder that holds reachwise-demo/ and starfield-buildathon-2026/ (see the shot list).
This only starts the service and sends it simulated days. It is not part of the submission.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = pathlib.Path.cwd()
SERVICE = HERE / "reachwise-demo" / "stage-2"
SIMULATOR = HERE / "starfield-buildathon-2026" / "challenges" / "exposure" / "test"
PORT, SEED, FIRST_DAY, LAST_DAY, PACE = 8080, 1, 21, 30, 0.7

sys.path.insert(0, str(SIMULATOR))
import world_2  # noqa: E402

url = f"http://localhost:{PORT}"
try:
    urllib.request.urlopen(url + "/health", timeout=1)
    sys.exit(f"Port {PORT} is already in use. Stop the other program and try again.")
except OSError:
    pass

server = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=SERVICE, env={
    **os.environ, "PORT": str(PORT), "DATA_DIR": tempfile.mkdtemp()})
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(url + "/health", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    world = world_2.World(world_2.make_quarter(SEED), world_2.Http(url), 2)
    while world.day < FIRST_DAY:
        world.step()
    token = world.ops
    print(f"\nDashboard: {url}/dashboard\nOps token: {token}\n")
    input("Open the dashboard, paste the token, click Open. Press Enter here to start the days. ")
    while world.day < LAST_DAY:
        day = world.day
        world.step()
        if world.ops != token:
            token = world.ops
            print(f"The simulator changed the ops token. New token: {token}")
        s = world.service.get("/summary", token)
        print(f"day {day}: plan made | open {s['open_exposures']} | overdue {s['overdue']} "
              f"| exploited {s['exploited_open']} | risk {s['risk']}", flush=True)
        time.sleep(PACE)
    input("\nDone. The dashboard stays up. Press Enter to stop it. ")
finally:
    server.terminate()
